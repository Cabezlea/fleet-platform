import { createRoot } from "react-dom/client";
import { useEffect, useState, type ReactNode } from "react";
import {
  LayoutDashboard,
  ClipboardList,
  Boxes,
  Truck,
  ReceiptText,
  ShoppingCart,
  ChartNoAxesCombined,
  Box,
  Settings2,
  LogOut,
  Menu,
  ArrowUpRight,
  ArrowLeft,
  Plus,
  Clock3,
  Wrench,
  Search,
  RefreshCw,
  ChevronRight,
  Building2,
  CalendarDays,
  Check,
  TriangleAlert,
  PanelLeft,
  BookOpen,
} from "lucide-react";
import {
  BarChart,
  Bar,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { request, type Workspace, type Detail, type Order } from "./api";
import { Drawer } from "./drawer";
import "@fontsource-variable/inter";
import "./style.css";

const money = (n: string | number | null) =>
  n == null
    ? "—"
    : Number(n).toLocaleString("en-US", { style: "currency", currency: "USD" });
const date = (d: string) =>
  d
    ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
      })
    : "—";
const clock = (d: string) =>
  new Date(d).toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  });
const route = () => location.hash.slice(1).split("/");
const titles: Record<string, string> = {
  home: "Operations overview",
  orders: "Work orders",
  units: "Fleet directory",
  inventory: "Inventory",
  purchase: "Purchasing",
  billing: "Billing",
  job: "Work order",
  journal: "Accounting",
  insights: "Performance",
  review: "Engineering",
};
const verbs: Record<string, string> = {
  estimate: "Build estimate",
  cancel: "Cancel order",
  proposal: "Publish proposal",
  decision: "Record decision",
  start: "Start work",
  charge: "Post cost",
  complete: "Complete work",
};
const palette: Record<string, string> = {
  started: "#087b68",
  pending: "#f0b54a",
  draft: "#718dec",
  approved: "#83d9bb",
  declined: "#dc7162",
};
const stages: Record<string, string> = {
  started: "In progress",
  pending: "Awaiting reply",
  draft: "Estimating",
  approved: "Ready to start",
  declined: "Declined",
};
function Table({
  headers,
  rows,
  empty = "No matching records.",
}: {
  headers: string[];
  rows: ReactNode[][];
  empty?: string;
}) {
  const [page, turn] = useState(0);
  const index = Math.min(page, Math.max(0, Math.ceil(rows.length / 20) - 1));
  return (
    <>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {headers.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(index * 20, index * 20 + 20).map((r, i) => (
              <tr key={i}>
                {r.map((cell, j) => (
                  <td key={j}>{cell ?? "—"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!rows.length && <p className="blank">{empty}</p>}
      {rows.length > 20 && (
        <div className="pad row">
          <button disabled={!index} onClick={() => turn(index - 1)}>
            Previous
          </button>
          {index + 1} / {Math.ceil(rows.length / 20)}
          <button
            disabled={(index + 1) * 20 >= rows.length}
            onClick={() => turn(index + 1)}
          >
            Next
          </button>
        </div>
      )}
    </>
  );
}
function Charts({ live }: { live: Order[] }) {
  const [limit, change] = useState(8);
  const rows = live
    .filter((o) => o.budget != null)
    .slice(0, limit)
    .reverse()
    .map((o) => ({
      order: o.ref,
      Estimated: Number(o.budget),
      Posted: Number(o.cost),
    }));
  let offset = 0;
  const slices = Object.entries(stages).map(([key, label]) => {
    const count = live.filter((o) => o.stage === key).length;
    const start = offset;
    offset += (count / (live.length || 1)) * 100;
    return { key, label, count, start, end: offset };
  });
  return (
    <div className="charts">
      <section>
        <div className="row pad">
          <h2>Job costs</h2>
          <select
            aria-label="Number of estimated jobs"
            value={limit}
            onChange={(e) => change(Number(e.target.value))}
          >
            <option value={8}>Last 8 estimates</option>
            <option value={5}>Last 5 estimates</option>
          </select>
        </div>
        <div className="legend">
          <span>
            <i />
            Estimated
          </span>
          <span>
            <i style={{ background: "#98dec1" }} />
            Posted
          </span>
        </div>
        <div className="bars">
          {rows.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={rows}
                barGap={4}
                margin={{ right: 15, top: 10, bottom: 2, left: 8 }}
              >
                <CartesianGrid
                  vertical={false}
                  strokeDasharray="4 4"
                  stroke="#dce5e4"
                />
                <XAxis
                  dataKey="order"
                  tickLine={false}
                  axisLine={false}
                  tickMargin={10}
                  tick={{ fill: "#697977", fontSize: 11 }}
                />
                <YAxis
                  tickFormatter={(v) => "$" + v.toLocaleString()}
                  tickLine={false}
                  axisLine={false}
                  tick={{ fill: "#697977", fontSize: 11 }}
                />
                <Tooltip
                  cursor={{ fill: "#f4f7f7" }}
                  formatter={(v) => money(Number(v))}
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="Estimated"
                  fill="#087b68"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={28}
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="Posted"
                  fill="#98dec1"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={28}
                />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <p className="blank">
              Add an estimate to an open order to compare costs.
            </p>
          )}
        </div>
      </section>
      <section>
        <div className="row pad">
          <h2>Service pipeline</h2>
          <a className="text" href="#orders">
            <ArrowUpRight />
          </a>
        </div>
        <div className="pipeline">
          <div
            className="donut"
            style={{
              background: live.length
                ? "conic-gradient(" +
                  slices
                    .filter((s) => s.count)
                    .map(
                      (s) =>
                        palette[s.key] +
                        " " +
                        s.start +
                        "% " +
                        (s.end - 0.28) +
                        "%,white " +
                        (s.end - 0.28) +
                        "% " +
                        s.end +
                        "%",
                    )
                    .join(",") +
                  ")"
                : "#edf2f1",
            }}
          >
            <div>
              <strong>{live.length}</strong>Open jobs
            </div>
          </div>
          <div>
            {slices.map((s) => (
              <a key={s.key} href={"#orders/" + s.key}>
                <i style={{ background: palette[s.key] }} />
                {s.label}
                <b>{s.count}</b>
              </a>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
function App() {
  const [data, update] = useState<Workspace>(),
    [[view = "home", id], navigate] = useState(route),
    [version, reload] = useState(0),
    [error, fail] = useState(""),
    [query, search] = useState(""),
    [path, open] = useState(""),
    [job, show] = useState<Detail>(),
    [mobile, menu] = useState(false),
    [notice, flash] = useState(""),
    [jobId, selectJob] = useState(""),
    [loading, wait] = useState(false);
  const page = view || "home";
  useEffect(() => {
    function go() {
      navigate(route());
      search("");
      menu(false);
      open("");
      show(undefined);
      selectJob(route()[0] === "inventory" ? route()[1] || "" : "");
    }
    go();
    window.addEventListener("hashchange", go);
    return () => window.removeEventListener("hashchange", go);
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => flash(""), 3200);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    let active = true;
    wait(true);
    fail("");
    Promise.all([
      request<Workspace>("/app/data/"),
      page === "job" && /^\d+$/.test(id)
        ? request<Detail>("/app/job/" + id + "/")
        : undefined,
    ])
      .then(([d, j]) => {
        if (active) {
          update(d);
          show(j);
        }
      })
      .catch((e) => {
        if (active) fail(e.message);
      })
      .finally(() => {
        if (active) wait(false);
      });
    return () => {
      active = false;
    };
  }, [version, page, id]);
  if (!data)
    return (
      <main>
        {error || "Opening Fleet Platform…"}
        {error && <button onClick={() => reload(version + 1)}>Retry</button>}
      </main>
    );
  const orders = data.orders || [],
    live = orders.filter((o) => o.live),
    bills = data.bills || [],
    inventory = data.inventory || [];
  const sum = (a: string[]) =>
    money(a.reduce((s, n) => s + Math.round(Number(n) * 100), 0) / 100);
  const filter = (o: object) =>
    Object.values(o)
      .join(" ")
      .toLowerCase()
      .includes(query.toLowerCase().trim());
  const match = (o: Order) =>
    page === "home" || !id || id === "open"
      ? o.live
      : id === "all" ||
        (id === "risk"
          ? o.risk || o.hold || o.expired
          : id === "closed"
            ? !o.live
            : o.stage === id);
  const filtered = orders.filter(match).filter(filter);
  const find = (
    <label className="search">
      <Search />
      <input
        type="search"
        aria-label="Search records"
        placeholder="Search records"
        value={query}
        onChange={(e) => search(e.target.value)}
      />
    </label>
  );
  const action = (label: string, url: string, primary = false) => (
    <button
      key={url}
      className={primary ? "primary" : ""}
      onClick={() => open(url)}
    >
      {primary && <Plus />}
      {label}
    </button>
  );
  const nav = (
    key: string,
    icon: ReactNode,
    label: string,
    href = "#" + key,
  ) => (
    <a
      className={
        page === key || (page === "job" && key === "orders") ? "active" : ""
      }
      href={href}
    >
      {icon}
      {label}
      {key === "orders" && <em>{live.length}</em>}
    </a>
  );
  const metric = (
    href: string,
    title: string,
    total: string | number,
    icon: ReactNode,
    color: string,
  ) => (
    <a className={"metric " + color} href={href}>
      <div>
        <span>{title}</span>
        <strong>{total}</strong>
      </div>
      <div className="symbol">{icon}</div>
    </a>
  );
  const tag = (o: Order) => <span className={"tag " + o.stage}>{o.label}</span>;
  const title = job?.ref || titles[page] || "Workspace";
  const rows = (
    <section>
      <div className="row pad">
        <h2>
          {page === "home" ? "Open work orders" : "Service queue"}{" "}
          <small>{filtered.length}</small>
        </h2>
        <div className="buttons">
          {find}
          {page === "home" ? (
            <a className="text" href="#orders">
              View all <ChevronRight />
            </a>
          ) : (
            <select
              aria-label="Filter by status"
              value={id || "open"}
              onChange={(e) => (location.hash = "orders/" + e.target.value)}
            >
              {Object.entries({
                open: "Open",
                ...stages,
                risk: "Needs attention",
                closed: "Closed",
                all: "All orders",
              }).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>
      <Table
        key={query + id}
        headers={[
          "Work order",
          "Customer",
          "Unit",
          "Repair",
          "Status",
          "Lead tech",
          "Job cost",
          "",
        ]}
        rows={filtered.map((o) => [
          <a href={"#job/" + o.id}>{o.ref}</a>,
          o.customer,
          o.unit,
          o.code,
          <>
            {tag(o)}
            {(o.risk || o.hold || o.expired) && o.live && (
              <TriangleAlert className="warn" aria-label="Needs review" />
            )}
          </>,
          o.lead,
          money(o.cost),
          <a aria-label={"View " + o.ref} href={"#job/" + o.id}>
            <ChevronRight />
          </a>,
        ])}
        empty="No matching orders. Use New work order to start intake."
      />
    </section>
  );
  return (
    <div className={mobile ? "mobile layout" : "layout"}>
      {mobile && (
        <button
          className="shade"
          aria-label="Close navigation"
          onClick={() => menu(false)}
        />
      )}
      <aside>
        <a className="logo" href="#home">
          <svg width="32" height="32" viewBox="0 0 34 34" fill="currentColor">
            <path d="M6 4h28l-5 7H2zm-4 10h23l-5 7H9l-6 10H0V18z" />
          </svg>
          Fleet Platform
        </a>
        <nav>
          <small>Workspace</small>
          {nav("home", <LayoutDashboard />, "Overview")}
          {data.orders && (
            <>
              {nav("orders", <ClipboardList />, "Work orders")}
              {nav("units", <Truck />, "Fleet directory")}
              {nav("review", <Box />, "Engineering")}
            </>
          )}
          {data.inventory && (
            <>
              <small>Supply</small>
              {nav("inventory", <Boxes />, "Inventory")}
              {nav("purchase", <ShoppingCart />, "Purchasing")}
            </>
          )}
          {(data.bills || data.performance) && <small>Finance</small>}
          {data.bills && (
            <>
              {nav("billing", <ReceiptText />, "Billing")}
              {nav("journal", <BookOpen />, "Accounting")}
            </>
          )}
          {data.performance &&
            nav("insights", <ChartNoAxesCombined />, "Performance")}
        </nav>
        <div className="bottom">
          {nav("admin", <Settings2 />, "Administration", "/")}
          <div className="profile">
            <b>{data.user[0].toUpperCase()}</b>
            <span>{data.user}</span>
            <form action="/logout/" method="post">
              <input
                type="hidden"
                name="csrfmiddlewaretoken"
                value={data.csrf}
              />
              <button aria-label="Sign out">
                <LogOut />
              </button>
            </form>
          </div>
        </div>
      </aside>
      <div className="body">
        <header>
          <button className="hamb" aria-label="Menu" onClick={() => menu(true)}>
            <Menu />
          </button>
          <PanelLeft className="desktop" />
          <Building2 />
          {data.company}
          <span />
          <div className="desktop">
            <CalendarDays />
            {new Date().toLocaleDateString("en-US", {
              weekday: "short",
              month: "short",
              day: "numeric",
              year: "numeric",
            })}
          </div>
          <button
            onClick={() => reload(version + 1)}
            aria-label="Refresh"
            disabled={loading}
          >
            <RefreshCw />
          </button>
        </header>
        <main>
          {error && <p className="error">{error}</p>}
          {notice && (
            <div className="toast">
              <Check />
              {notice}
            </div>
          )}
          {page === "job" && (
            <a className="text" href="#orders">
              <ArrowLeft /> Work orders
            </a>
          )}
          <div className="row title">
            <h1>{title}</h1>
            <div className="buttons">
              {(page === "home" || page === "orders") &&
                data.orders &&
                action("New work order", "/ops/", true)}
              {page === "inventory" && (
                <>
                  {action("Location", "/stock/new/site/")}
                  {action("Opening balance", "/stock/new/opening/")}
                  {action("Catalog item", "/stock/new/item/", true)}
                </>
              )}
              {page === "purchase" && (
                <>
                  {action("Supplier", "/stock/new/supplier/")}
                  {action("Supplier quote", "/stock/new/quote/")}
                  {action("Purchase order", "/stock/new/po/", true)}
                </>
              )}
              {page === "job" && job && tag(job)}
            </div>
          </div>
          {page === "home" && (
            <>
              <div className="metrics">
                {data.orders && (
                  <>
                    {metric(
                      "#orders",
                      "Open orders",
                      live.length,
                      <ClipboardList />,
                      "green",
                    )}
                    {metric(
                      "#orders/pending",
                      "Awaiting reply",
                      live.filter((o) => o.stage === "pending").length,
                      <Clock3 />,
                      "yellow",
                    )}
                    {metric(
                      "#orders/started",
                      "In progress",
                      live.filter((o) => o.stage === "started").length,
                      <Wrench />,
                      "blue",
                    )}
                  </>
                )}
                {data.bills &&
                  metric(
                    "#billing",
                    "Outstanding",
                    sum(bills.map((b) => b.balance)),
                    <ReceiptText />,
                    "purple",
                  )}
                {!data.orders &&
                  data.inventory &&
                  metric(
                    "#inventory",
                    "Stock on hand",
                    sum(inventory.map((b) => b.value)),
                    <Boxes />,
                    "green",
                  )}
              </div>
              {data.orders ? (
                <Charts live={live} />
              ) : (
                <section className="pad">
                  <h2>{data.company}</h2>
                  <p>
                    Choose an area in the menu. Access is based on your staff
                    permissions.
                  </p>
                </section>
              )}
            </>
          )}
          {(page === "home" || page === "orders") && data.orders && rows}
          {page === "job" && job && (
            <>
              <section className="pad">
                <div className="row">
                  <h2>
                    {job.customer} · Unit {job.unit}
                  </h2>
                  <span>{date(job.opened)}</span>
                </div>
                <p>
                  <b>{job.code}</b> · {job.complaint}
                </p>
                {job.correction && <p>{job.correction}</p>}
                {(job.expired || job.risk || job.hold) && job.live && (
                  <p className="error">
                    {job.expired && "Supplier pricing expired. "}
                    {job.hold && "Approval belongs to an earlier revision. "}
                    {job.risk && "Review cost overrun or target price."}
                  </p>
                )}
                <div className="buttons">
                  {job.allowed
                    .sort(
                      (a, b) => Number(a === "cancel") - Number(b === "cancel"),
                    )
                    .map((k) =>
                      action(
                        k === "estimate" && job.revisions.length
                          ? "Revise estimate"
                          : verbs[k],
                        "/ops/" + job.id + "/?action=" + k,
                      ),
                    )}
                  {data.inventory && job.live && (
                    <a className="btn" href={"#inventory/" + job.id}>
                      Job stock
                    </a>
                  )}
                  <a className="btn" href={"/review/" + job.id + "/"}>
                    Bid review <ArrowUpRight />
                  </a>
                  <a className="btn" href={"/ops/" + job.id + "/"}>
                    Service file <ArrowUpRight />
                  </a>
                </div>
              </section>
              <div className="metrics">
                {metric(
                  "#job/" + id,
                  "Estimated cost",
                  money(job.budget),
                  <ClipboardList />,
                  "green",
                )}
                {metric(
                  "#job/" + id,
                  "Posted cost",
                  money(job.cost),
                  <Wrench />,
                  "blue",
                )}
                {metric(
                  "#job/" + id,
                  "Bid before tax",
                  money(job.price),
                  <ReceiptText />,
                  "purple",
                )}
              </div>
              <div className="split">
                <section className="pad">
                  <h2>Estimate revisions</h2>
                  {job.revisions.map((r) => (
                    <details key={r.number} open={r === job.revisions[0]}>
                      <summary>
                        R{r.number} · {r.reason} · {money(r.cost)}
                      </summary>
                      <p>
                        Target {Number(r.target)}% · Required bid{" "}
                        {money(r.required)}
                      </p>
                      {r.lines.map((l, i) => (
                        <div key={i} className="row entry">
                          {l.name} · {Number(l.qty)} {l.unit}
                          <b>{money(l.amount)}</b>
                        </div>
                      ))}
                    </details>
                  ))}
                  {!job.revisions.length && <p>No estimate recorded.</p>}
                </section>
                <section className="pad">
                  <h2>Activity</h2>
                  {job.events.map((e, i) => (
                    <div key={i} className="entry">
                      <div className="row">
                        <b>{e.kind}</b>
                        {e.amount && money(e.amount)}
                      </div>
                      <p>{e.note}</p>
                      <small>
                        {e.who} · {clock(e.created)}
                      </small>
                    </div>
                  ))}
                </section>
              </div>
            </>
          )}
          {page === "units" && data.units && (
            <section>
              <div className="row pad">
                {find}
                <a href="/fleet/unit/">Manage equipment ↗</a>
              </div>
              <Table
                headers={[
                  "Customer",
                  "Unit",
                  "Equipment",
                  "VIN",
                  "Make",
                  "Model",
                  "Orders",
                ]}
                rows={data.units.filter(filter).map((u) => [
                  u.customer,
                  u.number,
                  u.kind,
                  u.vin,
                  u.make,
                  u.model,
                  <div className="buttons">
                    {orders
                      .filter(
                        (o) => o.customer === u.customer && o.unit === u.number,
                      )
                      .map((o) => (
                        <a key={o.id} href={"#job/" + o.id}>
                          {o.ref}
                        </a>
                      ))}
                  </div>,
                ])}
              />
            </section>
          )}
          {page === "inventory" && data.inventory && (
            <>
              <section>
                <div className="pad row">
                  {find}
                  <select
                    aria-label="Work order for movements"
                    value={jobId}
                    onChange={(e) => selectJob(e.target.value)}
                  >
                    <option value="">
                      Select job for stock issue or return
                    </option>
                    {live.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.ref} · {o.customer}
                      </option>
                    ))}
                  </select>
                </div>
                <Table
                  headers={[
                    "Item / lot",
                    "Location",
                    "On hand",
                    "Held",
                    "Available",
                    "Value",
                    "Movement",
                  ]}
                  rows={inventory.filter(filter).map((b) => [
                    <>
                      <b>{b.sku}</b>
                      <small>{b.lot}</small>
                    </>,
                    b.site,
                    Number(b.onHand) + " " + b.unit,
                    Number(b.held),
                    Number(b.available),
                    money(b.value),
                    <div className="buttons">
                      {(jobId
                        ? ["reserve", "issue", "release", "return"]
                        : ["transfer", "count", "vendor-return"]
                      ).map((k) =>
                        action(
                          k[0].toUpperCase() + k.slice(1).replace("-", " "),
                          "/stock/" +
                            b.id +
                            "/" +
                            k +
                            "/" +
                            (jobId ? "?job=" + jobId : ""),
                        ),
                      )}
                    </div>,
                  ])}
                />
              </section>
              <section>
                <h2 className="pad">Parts catalog</h2>
                <Table
                  headers={[
                    "SKU",
                    "Description",
                    "Available",
                    "Reorder point",
                    "Pricing",
                  ]}
                  rows={data.items!.filter(filter).map((i) => {
                    const available = inventory
                      .filter((b) => b.sku === i.sku)
                      .reduce((n, b) => n + Number(b.available), 0);
                    return [
                      i.sku,
                      i.description,
                      Number(available.toFixed(3)) + " " + i.unit,
                      <span
                        className={
                          available < Number(i.minimum) ? "tag pending" : ""
                        }
                      >
                        {Number(i.minimum)} {i.unit}
                      </span>,
                      action("Get quote", "/stock/new/quote/?item=" + i.id),
                    ];
                  })}
                />
              </section>
              <section>
                <div className="pad row">
                  <h2>Last 100 movements</h2>
                  <a href="/stock/ledger/">Full ledger ↗</a>
                </div>
                <Table
                  headers={[
                    "Date",
                    "Item",
                    "Location",
                    "Movement",
                    "Quantity",
                    "After",
                    "By",
                    "Reason",
                  ]}
                  rows={data
                    .moves!.filter(filter)
                    .map((m) => [
                      clock(m.created),
                      m.sku,
                      m.site,
                      m.action,
                      Number(m.quantity),
                      Number(m.after),
                      m.who,
                      m.note,
                    ])}
                />
              </section>
            </>
          )}
          {page === "purchase" && data.purchase && (
            <>
              <section>
                <div className="pad row">
                  <h2>Purchase orders</h2>
                  {find}
                </div>
                <Table
                  headers={[
                    "Order",
                    "Vendor",
                    "Destination",
                    "Expected",
                    "Status",
                    "Amount",
                    "Open balances",
                  ]}
                  rows={data.purchase.filter(filter).map((p) => [
                    <a href={"/buy/" + p.id + "/"}>{p.ref} ↗</a>,
                    p.supplier,
                    p.site,
                    date(p.expected),
                    p.phase,
                    money(p.total),
                    <div className="buttons">
                      {p.lines.map((l) =>
                        action(
                          "Receive " +
                            l.sku +
                            " · " +
                            Number(l.remaining) +
                            " " +
                            l.unit,
                          "/buy/receive/" + l.id + "/",
                        ),
                      )}
                      {!!p.lines.length &&
                        action("Stop", "/buy/" + p.id + "/stop/")}
                    </div>,
                  ])}
                />
              </section>
              <section>
                <h2 className="pad">Unordered quotes</h2>
                <Table
                  headers={[
                    "Supplier",
                    "Reference",
                    "SKU",
                    "Quantity",
                    "Landed total",
                    "Cost per unit",
                    "Valid until",
                  ]}
                  rows={data
                    .quotes!.filter(filter)
                    .map((q) => [
                      q.supplier,
                      q.ref,
                      q.sku,
                      Number(q.quantity),
                      money(q.landed),
                      "$" + Number(q.rate).toFixed(4),
                      q.expired ? "Expired" : date(q.expires),
                    ])}
                />
              </section>
            </>
          )}
          {page === "billing" && data.bills && (
            <>
              <div className="metrics">
                {metric(
                  "#billing",
                  "Outstanding",
                  sum(bills.map((b) => b.balance)),
                  <ReceiptText />,
                  "green",
                )}
                {metric(
                  "#billing",
                  "Past due",
                  sum(bills.filter((b) => b.late).map((b) => b.balance)),
                  <Clock3 />,
                  "yellow",
                )}
                {metric(
                  "#billing",
                  "Net received",
                  sum(bills.map((b) => b.paid)),
                  <BookOpen />,
                  "blue",
                )}
              </div>
              {!!data.ready?.length && (
                <section>
                  <h2 className="pad">Ready to invoice</h2>
                  <Table
                    headers={["Reference", "Job", "Customer", "Before tax", ""]}
                    rows={data.ready.map((e) => [
                      e.ref,
                      e.job,
                      e.customer,
                      money(e.amount),
                      action("Issue invoice", "/billing/issue/" + e.id + "/"),
                    ])}
                  />
                </section>
              )}
              <section>
                <div className="pad row">
                  <h2>Invoices</h2>
                  {find}
                </div>
                <Table
                  headers={[
                    "Invoice",
                    "Customer",
                    "Due",
                    "Status",
                    "Total",
                    "Balance",
                    "Actions",
                  ]}
                  rows={bills.filter(filter).map((b) => [
                    <a href={"/billing/" + b.id + "/"}>{b.ref} ↗</a>,
                    b.customer,
                    date(b.due),
                    <span
                      className={
                        "tag " +
                        (b.late
                          ? "declined"
                          : Number(b.balance)
                            ? "pending"
                            : "started")
                      }
                    >
                      {b.void
                        ? "Void"
                        : b.late
                          ? b.late + " days late"
                          : Number(b.balance)
                            ? "Open"
                            : "Settled"}
                    </span>,
                    money(b.total),
                    money(b.balance),
                    <div className="buttons">
                      {!!Number(b.balance) &&
                        action("Payment", "/billing/" + b.id + "/pay/")}
                      {b.reissue &&
                        action("Reissue", "/app/reissue/" + b.id + "/")}
                      {!b.void &&
                        action(
                          "Correct or refund",
                          "/app/adjust/" + b.id + "/",
                        )}
                    </div>,
                  ])}
                />
              </section>
              <section>
                <h2 className="pad">Correction history</h2>
                <Table
                  headers={[
                    "Invoice",
                    "Type",
                    "Reference",
                    "Credit",
                    "Cash out / reversed",
                    "Reason",
                    "By",
                  ]}
                  rows={bills.flatMap((b) =>
                    b.adjustments.map((a) => [
                      b.ref,
                      a.kind,
                      a.ref,
                      money(a.credit),
                      money(a.cash),
                      a.why,
                      a.who,
                    ]),
                  )}
                />
              </section>
            </>
          )}
          {page === "journal" && data.journal && (
            <>
              <div className="metrics">
                {metric(
                  "#journal",
                  "Unsent",
                  data.journal.pending,
                  <Clock3 />,
                  "yellow",
                )}
                {metric(
                  "#journal",
                  "Posted",
                  data.journal.sent,
                  <Check />,
                  "green",
                )}
                {metric(
                  "#journal",
                  "Errors",
                  data.journal.errors,
                  <TriangleAlert />,
                  "purple",
                )}
              </div>
              <section className="pad">
                <h2>QuickBooks Online</h2>
                <p>
                  Invoices, payments and adjustments created after migration
                  produce journal entries. An administrator must configure
                  accounts and run the export. Unsent includes failed entries.
                  No cash is transferred.
                </p>
              </section>
            </>
          )}
          {page === "review" && data.engineering && (
            <>
              <section>
                <div className="row pad">
                  <h2>Drawing library</h2>
                  <div className="buttons">
                    {find}
                    {data.engineering.caps.material &&
                      action("New material", "/app/material/")}
                    {data.engineering.caps.upload &&
                      action("Import STEP", "/app/drawing/", true)}
                  </div>
                </div>
                <Table
                  headers={[
                    "Drawing",
                    "Solids",
                    "Net mass",
                    "Imported",
                    "Actions",
                  ]}
                  rows={data.engineering.drawings.filter(filter).map((d) => [
                    <a href={"/purchasing/drawing/" + d.id + "/source/"}>
                      {d.name} ↓
                    </a>,
                    d.bodies.length,
                    d.bodies.every((b) => b.kg)
                      ? d.bodies
                          .reduce((v, b) => v + Number(b.kg), 0)
                          .toFixed(5) + " kg"
                      : "Assign materials",
                    date(d.created),
                    <div className="buttons">
                      <a href={"#review/" + d.id}>Inspect</a>
                      {!d.used &&
                        data.engineering!.caps.assign &&
                        action(
                          "Materials",
                          "/app/drawing/" + d.id + "/assign/",
                        )}
                      {data.engineering!.caps.estimate &&
                        d.bodies.every((b) => b.kg) &&
                        action("New batch", "/app/drawing/" + d.id + "/batch/")}
                    </div>,
                  ])}
                  empty="No drawings available. Authorized users can import a STEP file."
                />
              </section>
              {data.engineering.drawings
                .filter((d) => String(d.id) === id)
                .map((d) => (
                  <section key={d.id}>
                    <h2 className="pad">{d.name}</h2>
                    <Table
                      headers={[
                        "Solid",
                        "Material",
                        "Envelope · mm",
                        "Volume · mm³",
                        "Area · mm²",
                        "Mass · kg",
                      ]}
                      rows={d.bodies.map((b) => [
                        b.number,
                        b.material,
                        b.size.map((x) => x.toFixed(2)).join(" × "),
                        b.volume.toFixed(2),
                        b.area.toFixed(2),
                        b.kg ? Number(b.kg).toFixed(6) : "—",
                      ])}
                    />
                  </section>
                ))}
              <section>
                <div className="row pad">
                  <h2>Pending bid reviews</h2>
                  <a href="/review/">Revision history ↗</a>
                </div>
                <Table
                  headers={[
                    "Order",
                    "Scope",
                    "Batch size",
                    "Entered costs",
                    "",
                  ]}
                  rows={data.engineering.batches.map((b) => [
                    <a href={"#job/" + b.order}>{b.ref}</a>,
                    b.description,
                    b.count,
                    money(b.cost),
                    action(
                      "Review bid",
                      "/review/" + b.order + "/?estimate=" + b.id,
                    ),
                  ])}
                />
              </section>
            </>
          )}
          {page === "insights" && data.results && (
            <>
              <div className="metrics">
                {metric(
                  "#insights",
                  "Net sales",
                  sum(data.results.map((b) => b.net)),
                  <ReceiptText />,
                  "green",
                )}
                {metric(
                  "#insights",
                  "Posted job cost",
                  sum(data.results.map((b) => b.cost)),
                  <Wrench />,
                  "blue",
                )}
                {metric(
                  "#insights",
                  "Gross profit",
                  sum(data.results.map((b) => b.profit)),
                  <ChartNoAxesCombined />,
                  "purple",
                )}
                {metric(
                  "#insights",
                  "Past due",
                  sum(data.results.filter((b) => b.late).map((b) => b.balance)),
                  <Clock3 />,
                  "yellow",
                )}
              </div>
              <section>
                <div className="row pad">
                  <h2>Issued invoices · All time</h2>
                  <div className="buttons">
                    {find}
                    <a href="/performance/">Customer & aging reports ↗</a>
                    <a className="btn" href="/performance/?csv=1">
                      Export all CSV
                    </a>
                  </div>
                </div>
                <Table
                  headers={[
                    "Invoice",
                    "Customer",
                    "Issued",
                    "Net sales",
                    "Job cost",
                    "Over / under",
                    "Profit",
                    "Margin",
                    "Outstanding",
                  ]}
                  rows={data.results
                    .filter(filter)
                    .map((b) => [
                      b.number,
                      b.customer,
                      date(b.issued),
                      money(b.net),
                      money(b.cost),
                      money(b.delta),
                      money(b.profit),
                      b.margin == null
                        ? "—"
                        : Number(b.margin).toFixed(1) + "%",
                      money(b.balance),
                    ])}
                />
              </section>
            </>
          )}
          {page === "journal" && data.journal && (
            <section>
              <div className="row pad">
                <h2>Latest 250 journal entries</h2>
                {find}
              </div>
              <Table
                headers={[
                  "Entry",
                  "Date",
                  "Invoice",
                  "Event",
                  "Debit (+) / Credit (−)",
                  "Status",
                ]}
                rows={data.journal.entries.filter(filter).map((j) => [
                  j.id,
                  date(j.date),
                  j.ref,
                  j.event,
                  <div>
                    {Object.entries(j.entries).map(([k, v]) => (
                      <div key={k}>
                        {k} · {money(v)}
                      </div>
                    ))}
                  </div>,
                  j.error ||
                    (j.remote ? j.target + " · " + j.remote : "Unsent"),
                ])}
              />
            </section>
          )}
        </main>
      </div>
      {path && (
        <Drawer
          key={path}
          data={data}
          path={path}
          close={() => open("")}
          done={(pk) => {
            open("");
            if (pk) location.hash = "job/" + pk;
            reload(version + 1);
            flash("Changes saved");
          }}
        />
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
