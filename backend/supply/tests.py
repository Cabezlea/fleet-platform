"""Regression checks use Django's isolated test database, never operational records."""

from decimal import Decimal
from uuid import uuid4
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from backend.fleet.models import WorkOrder, Customer, Unit, BidRevision, ServiceEvent
from backend.fleet.operations import state, orders, perform, save_estimate
from backend.purchasing.models import CostLine, Supplier
from .models import Site, Item, Quote, Balance, Invoice, PortalAccess
from .services import place, receive, move


class ShopFlow(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("supervisor")
        self.client.force_login(self.user)
        self.account = Customer.objects.create(name="Fleet A")
        self.buyer = User.objects.create(username="buyer")
        self.access = PortalAccess.objects.create(user=self.buyer, customer=self.account)
        unit = Unit.objects.create(number="001", customer=self.account, kind="van")
        self.job = WorkOrder.objects.create(
            unit=unit, reference="WO-A", repair_code="hinge", complaint="Replace hinge"
        )
        self.path = f"/portal/{self.job.pk}/"
        self.scope("Initial repair")
        self.supplier = Supplier.objects.create(name="Vendor")
        self.shop = Site.objects.create(name="Shop", kind="shop")
        self.truck = Site.objects.create(name="Truck", kind="truck")
        self.item = Item.objects.create(sku="H", description="Hinge", unit="each")

    def current(self):
        return state(orders().get(pk=self.job.pk))

    def scope(self, note):
        save_estimate(
            self.current(),
            self.user,
            dict(scope=note, bid=Decimal("100"), target=Decimal("35")),
            [
                CostLine(
                    category="Stock",
                    specification="Hinge",
                    quantity=Decimal("1"),
                    unit="each",
                    rate_usd=Decimal("20"),
                    reference="Internal vendor reference",
                )
            ],
        )
        perform(
            self.current(),
            self.user,
            "proposal",
            dict(scope=note, price=Decimal("100"), override=""),
        )

    def reply(self, token):
        return self.client.post(
            self.path, dict(token=token, confirmed="on", decision="approved", evidence="PO 1")
        )

    def start(self):
        self.client.force_login(self.buyer)
        token = self.current().offer.pk
        self.assertEqual(self.reply(token).status_code, 302)
        self.assertEqual(self.reply(token).status_code, 404)
        self.client.force_login(self.user)
        perform(self.current(), self.user, "start", {"technician": "Tech"})

    def stock(self):
        return receive(
            self.user,
            dict(
                site=self.shop,
                item=self.item,
                quantity=Decimal("10"),
                freight=Decimal("10"),
                amount=Decimal("90"),
                date=timezone.localdate(),
                reference="Opening",
                line_no=1,
            ),
        ).balances.get()

    def entry(self, b, action, n, **other):
        b.refresh_from_db()
        return move(
            self.user,
            b.pk,
            action,
            dict(
                version=b.version,
                quantity=Decimal(n),
                order=self.job,
                revision=self.current().latest.pk,
                note="Log",
                **other,
            ),
        )

    def test_portal_scope_and_company_isolation(self):
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get("/stock/").status_code, 302)
        self.assertNotContains(self.client.get(self.path), "Internal vendor reference")
        token = self.current().offer.pk
        self.scope("New scope")
        self.assertEqual(self.reply(token).status_code, 409)
        self.access.customer = Customer.objects.create(name="Fleet B")
        self.access.save()
        self.assertEqual(self.client.get(self.path).status_code, 404)
        self.assertEqual(self.reply(self.current().offer.pk).status_code, 404)
        self.assertEqual(self.current().stage, "pending")

    def test_inventory_to_invoice(self):
        self.start()
        b = self.stock()
        self.entry(b, "reserve", "8")
        with self.assertRaises(ValidationError):
            self.entry(b, "transfer", "3", destination=self.truck)
        self.entry(b, "transfer", "2", destination=self.truck)
        issue = self.entry(b, "issue", "3")
        self.assertEqual(self.current().actual, 30)
        self.entry(b, "return", "1", original=issue)
        self.assertEqual(self.current().actual, 20)
        close = dict(invoice="INV-A", final=Decimal("100"), correction="Done")
        with self.assertRaises(ValidationError):
            perform(self.current(), self.user, "complete", close)
        self.entry(b, "release", "5")
        perform(self.current(), self.user, "complete", close)
        date = timezone.localdate()
        url = f"/billing/issue/{self.current().closed.pk}/"
        self.assertEqual(
            self.client.post(
                url, dict(issued=date, due=date, tax=5, scope="Done", token=uuid4())
            ).status_code,
            302,
        )
        invoice = Invoice.objects.get()
        url = f"/billing/{invoice.pk}/pay/"
        data = dict(token=uuid4(), amount=55, reference="P1", received=date)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.post(url, data).status_code, 200)
        invoice.refresh_from_db()
        self.assertEqual(invoice.outstanding, 50)
        self.assertEqual(invoice.profit, 80)
        self.assertContains(self.client.get("/performance/"), "80.00%")
        self.assertContains(self.client.get("/performance/?csv=1"), "INV-A")

    def test_revision_blocks_issue_until_reapproved(self):
        self.start()
        b = self.stock()
        self.scope("New scope")
        with self.assertRaises(ValidationError):
            self.entry(b, "issue", 1)
        b.refresh_from_db()
        self.assertEqual(b.on_hand, 10)
        self.assertTrue(self.current().hold)

    def test_partial_receipt_and_duplicate_rollback(self):
        quote = Quote.objects.create(
            item=self.item, supplier=self.supplier, quantity=10, price=10, author=self.user
        )
        po = place(
            self.user, dict(quotes=[quote], number="PO1", destination=self.shop, expected=None)
        )
        line = po.lines.get()
        data = dict(
            quantity=Decimal(4),
            amount=Decimal(4),
            freight=Decimal(0),
            date=timezone.localdate(),
            reference="Invoice",
            line_no=1,
        )
        receive(self.user, data, line.pk)
        self.assertEqual(po.phase, "Partial")
        url = f"/buy/receive/{line.pk}/"
        self.assertContains(
            self.client.post(url, dict(**data, token=uuid4())), "Duplicate reference"
        )
        line.refresh_from_db()
        self.assertEqual(line.remaining, 6)
        self.assertEqual(Balance.objects.count(), 1)

    def test_staff_permissions_are_separate(self):
        from django.contrib.auth.models import Permission

        clerk = User.objects.create(username="clerk", is_staff=True)
        clerk.user_permissions.add(Permission.objects.get(codename="operate_supply"))
        self.client.force_login(clerk)
        self.assertEqual(self.client.get("/stock/").status_code, 200)
        self.assertEqual(self.client.get("/buy/").status_code, 200)
        for path in ("/ops/", "/review/", "/billing/", "/performance/", "/portal/"):
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_opening_count_and_version_guard(self):
        b = self.stock()
        data = dict(version=b.version, quantity=8, note="Count")
        self.entry(b, "count", 8)
        with self.assertRaises(ValidationError):
            move(self.user, b.pk, "count", data)
        b.refresh_from_db()
        self.assertEqual(b.on_hand, 8)
        self.assertEqual(b.moves.count(), 2)
