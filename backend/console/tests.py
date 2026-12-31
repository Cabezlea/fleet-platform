from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from decimal import Decimal as D
from io import StringIO
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4
from django.contrib.auth.models import User, Permission
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.db import connection, connections, IntegrityError
from django.test import Client, TransactionTestCase, TestCase
from django.utils import timezone
from backend.fleet.models import Customer, Unit, WorkOrder, ServiceEvent
from backend.supply.services import collect, invoice
from backend.supply.models import Payment
from .finance import adjust
from .models import Journal, Correction


def billing_setup(case):
    case.user = User.objects.create_superuser("operator")
    case.client.force_login(case.user)
    customer = Customer.objects.create(name="Fleet")
    unit = Unit.objects.create(customer=customer, number="U1", kind="van")
    job = WorkOrder.objects.create(
        unit=unit, reference="WO", repair_code="Door", complaint="Repair"
    )
    close = ServiceEvent.objects.create(
        order=job,
        author=case.user,
        sequence=1,
        kind="complete",
        note="B1",
        amount=D("100"),
        data={"cost": "45"},
    )
    case.today = timezone.localdate()
    case.bill = invoice(
        case.user, close.pk, dict(issued=case.today, due=case.today, scope="Door", tax=D("8"))
    )
    case.pay = dict(reference="P", amount=D("108"), received=case.today)


class FinanceTests(TestCase):
    def setUp(self):
        billing_setup(self)

    def change(self, kind, sales="0", tax="0", cash="0", ref="C1", payment=None):
        adjust(
            self.user,
            self.bill.pk,
            dict(
                kind=kind,
                reference=ref,
                explanation="Reason",
                sales=D(sales),
                tax=D(tax),
                cash=D(cash),
                payment=payment,
            ),
        )
        self.bill.refresh_from_db()

    def test_credit_duplicate_void_and_bounds(self):
        self.change("credit", "10", "1")
        self.assertEqual(self.bill.outstanding, 97)
        with self.assertRaises(IntegrityError):
            self.change("credit", "1", ref="c1")
        with self.assertRaises(ValidationError):
            self.change("credit", tax="8", ref="C2")
        self.change("void", ref="C3")
        self.assertEqual(self.bill.total, 0)
        with self.assertRaises(ValidationError):
            collect(self.user, self.bill.pk, self.pay)
        self.assertEqual(Correction.objects.count(), 2)

    def test_reissue_preserves_void_and_blocks_duplicate(self):
        from .finance import reissue

        self.change("void")
        data = dict(
            number="B2",
            issued=self.today,
            due=self.today,
            scope="Corrected",
            subtotal=D("101"),
            tax=D(5),
        )
        with self.assertRaises(ValidationError):
            reissue(self.user, self.bill.pk, data)
        data["subtotal"] = D("95")
        replacement = reissue(self.user, self.bill.pk, data)
        self.assertEqual(replacement.outstanding, 100)
        self.assertEqual(replacement.replaces_id, self.bill.pk)
        self.assertTrue(replacement.replaces.voided)
        with self.assertRaises(ValidationError):
            reissue(self.user, self.bill.pk, dict(data, number="B3"))
        summary = self.client.get("/app/data/").json()
        self.assertFalse(summary["ready"])
        self.assertEqual(len(summary["bills"]), 2)

    def test_refund_and_reversal(self):
        collect(self.user, self.bill.pk, self.pay)
        pk = Payment.objects.get().pk
        self.change("refund", "10", "1", "11", payment=pk)
        self.assertEqual(self.bill.outstanding, 0)
        self.assertEqual(self.bill.paid, 97)
        with self.assertRaises(ValidationError):
            self.change("reverse", cash="98", payment=pk, ref="C2")
        self.change("reverse", cash="15", payment=pk, ref="C3")
        self.assertEqual(self.bill.outstanding, 15)
        for entry in Journal.objects.all():
            self.assertEqual(sum(map(D, entry.entries.values())), 0)

    def test_permissions_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get("/app/data/").status_code, 302)
        clerk = User.objects.create(username="clerk", is_staff=True)
        clerk.user_permissions.add(Permission.objects.get(codename="operate_supply"))
        client.force_login(clerk)
        data = client.get("/app/data/").json()
        self.assertNotIn("bills", data)
        self.assertNotIn("orders", data)
        self.assertEqual(client.get(f"/app/adjust/{self.bill.pk}/").status_code, 403)
        self.assertEqual(client.post("/stock/new/site/", {"name": "A"}).status_code, 403)
        self.assertEqual(client.get("/app/health/").status_code, 204)

    def test_receipt_replay(self):
        path = f"/billing/{self.bill.pk}/pay/"
        data = dict(self.pay, amount=30, token=uuid4())
        self.assertTrue(self.client.post(path, data, HTTP_X_FLEET="1").json()["ok"])
        data["reference"] = "another"
        self.assertTrue(self.client.post(path, data, HTTP_X_FLEET="1").json()["errors"])
        self.assertEqual(Payment.objects.count(), 1)

    @patch.dict(
        "os.environ",
        QBO_MODE="sandbox",
        QBO_CLEARING="1",
        QBO_TAX="2",
        QBO_CASH="3",
        QBO_SALES="4",
        QBO_REALM="11",
        QBO_ACCESS_TOKEN="fake",
    )
    @patch("backend.console.management.commands.sync_books.send")
    def test_sync_retries(self, send):
        def run(**kwargs):
            call_command("sync_books", stdout=StringIO(), **kwargs)

        run()
        send.assert_not_called()
        send.side_effect = TimeoutError
        with self.assertRaises(CommandError):
            run(send="11")
        with self.assertRaises(CommandError):
            run(send="11")
        self.assertEqual(send.call_count, 1)
        send.side_effect = None
        send.return_value = "42"
        run(send="11", retry=Journal.objects.get().pk)
        run(send="11")
        self.assertEqual(send.call_count, 2)
        self.assertEqual(Journal.objects.get().remote_id, "42")


@skipUnless(connection.vendor == "postgresql", "Row locks require PostgreSQL")
class Contention(TransactionTestCase):
    def test_competing_payments(self):
        billing_setup(self)
        barrier = Barrier(2)

        def pay(reference):
            try:
                barrier.wait(timeout=8)
                collect(self.user, self.bill.pk, dict(self.pay, reference=reference))
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sum(workers.map(pay, ["one", "two"])), 1)
        self.bill.refresh_from_db()
        self.assertEqual(self.bill.outstanding, 0)
        self.assertEqual(Payment.objects.count(), 1)

    def test_login_throttle(self):
        with patch("backend.console.middleware.time.time", return_value=1810000000):
            for _ in range(30):
                self.client.post("/login/", {})
            self.assertEqual(self.client.post("/portal/login/", {}).status_code, 429)
