export type Order = {
  id: number;
  ref: string;
  customer: string;
  unit: string;
  code: string;
  opened: string;
  stage: string;
  label: string;
  live: boolean;
  hold: boolean;
  lead: string | null;
  risk: boolean;
  expired: boolean;
  cost: string;
  price: string | null;
  budget: string | null;
};
export type Detail = Order & {
  complaint: string;
  correction: string;
  allowed: string[];
  events: {
    who: string;
    kind: string;
    note: string;
    amount: string | null;
    created: string;
  }[];
  revisions: {
    number: number;
    reason: string;
    cost: string;
    required: string;
    target: string;
    lines: { name: string; qty: string; unit: string; amount: string }[];
  }[];
};
export type Workspace = {
  company: string;
  user: string;
  csrf: string;
  performance: boolean;
  orders?: Order[];
  units?: {
    number: string;
    customer: string;
    kind: string;
    vin: string;
    make: string;
    model: string;
  }[];
  inventory?: {
    id: number;
    sku: string;
    description: string;
    site: string;
    available: string;
    held: string;
    onHand: string;
    value: string;
    unit: string;
    lot: string;
  }[];
  items?: {
    id: number;
    sku: string;
    description: string;
    minimum: string;
    unit: string;
  }[];
  quotes?: {
    id: number;
    supplier: string;
    ref: string;
    sku: string;
    quantity: string;
    landed: string;
    rate: string;
    expires: string;
    expired: boolean;
  }[];
  purchase?: {
    id: number;
    ref: string;
    supplier: string;
    site: string;
    expected: string;
    phase: string;
    total: string;
    lines: { id: number; sku: string; remaining: string; unit: string }[];
  }[];
  moves?: {
    sku: string;
    site: string;
    who: string;
    created: string;
    action: string;
    quantity: string;
    after: string;
    note: string;
  }[];
  ready?: {
    id: number;
    ref: string;
    amount: string;
    job: string;
    customer: string;
  }[];
  bills?: {
    id: number;
    ref: string;
    customer: string;
    job: string;
    due: string;
    issued: string;
    late: number;
    net: string;
    total: string;
    paid: string;
    balance: string;
    void: boolean;
    reissue: boolean;
    adjustments: {
      kind: string;
      ref: string;
      credit: string;
      cash: string;
      why: string;
      who: string;
    }[];
  }[];
  engineering?: {
    caps: {
      view: boolean;
      upload: boolean;
      assign: boolean;
      estimate: boolean;
      material: boolean;
    };
    drawings: {
      id: number;
      name: string;
      created: string;
      used: boolean;
      bodies: {
        number: number;
        volume: number;
        area: number;
        size: number[];
        kg: string | null;
        material: string | null;
      }[];
    }[];
    batches: {
      id: number;
      ref: string;
      order: number;
      drawing: number;
      description: string;
      count: number;
      cost: string;
    }[];
  };
  results?: {
    number: string;
    customer: string;
    issued: string;
    net: string;
    cost: string;
    delta: string | null;
    profit: string;
    margin: string | null;
    balance: string;
    late: number;
  }[];
  journal?: {
    entries: {
      id: number;
      ref: string;
      event: string;
      date: string;
      remote: string;
      error: string;
      entries: Record<string, string>;
      target: string;
    }[];
    pending: number;
    sent: number;
    errors: number;
  };
};
export async function request<T>(
  path: string,
  body?: FormData,
  csrf?: string,
): Promise<T> {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "X-Fleet": "1", "X-CSRFToken": csrf || "" },
    body,
    cache: "no-store",
  });
  if (response.redirected && new URL(response.url).pathname === "/login/") {
    location.assign("/login/?next=/app/");
    throw Error("Sign in again.");
  }
  if (response.status === 403)
    throw Error("Permission denied or sign-in expired. Refresh the page.");
  if (response.redirected)
    throw Error(
      "The record changed. Close this panel and refresh before continuing.",
    );
  if (!response.ok)
    throw Error(
      "Could not confirm the request. Refresh and check the record before retrying.",
    );
  return response.json();
}
