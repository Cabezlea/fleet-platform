import { useEffect, useRef, useState } from "react";
import { X, Plus, Trash2 } from "lucide-react";
import { request, type Workspace } from "./api";
type Field = {
  name: string;
  kind: string;
  label: string;
  required: boolean;
  value: string;
  errors: string[];
  help: string;
  choices: [string, string][] | null;
};
type Schema = {
  title: string;
  summary: string;
  button: string;
  hidden: Record<string, string>;
  fields: Field[];
  errors: string[];
  lines?: Field[][];
  prototype?: Field[];
  ok?: boolean;
  job?: number;
};
function Input({ f, index }: { f: Field; index?: number }) {
  const name =
    index === undefined
      ? f.name
      : f.name.replace(/^form-(?:\d+|__prefix__)-/, "form-" + index + "-");
  const attrs = { name, required: f.required, defaultValue: f.value ?? "" };
  if (f.kind === "hidden") return <input type="hidden" {...attrs} />;
  return (
    <label className={"field " + f.kind}>
      {f.label}
      {!f.required && <small> Optional</small>}
      {f.kind === "multi" ? (
        <div className="options">
          {f.choices?.map(([id, text]) => (
            <label key={id}>
              <input
                type="checkbox"
                name={name}
                value={id}
                defaultChecked={Array.isArray(f.value) && f.value.includes(id)}
              />
              {text}
            </label>
          ))}
          {!f.choices?.length && (
            <p>No eligible lines. Check supplier quotes.</p>
          )}
        </div>
      ) : f.kind === "select" ? (
        <select {...attrs}>
          {f.choices?.map(([id, text]) => (
            <option key={id} value={id}>
              {text}
            </option>
          ))}
        </select>
      ) : f.kind === "textarea" ? (
        <textarea {...attrs} rows={3} />
      ) : f.kind === "checkbox" ? (
        <input
          type="checkbox"
          name={name}
          required={f.required}
          defaultChecked={!!f.value}
        />
      ) : (
        <input
          {...attrs}
          type={f.kind}
          step={f.kind === "number" ? "any" : undefined}
          list={["customer", "repair_code"].includes(name) ? name : undefined}
        />
      )}
      {f.help && <small>{f.help}</small>}
      {f.errors.map((e) => (
        <p key={e} className="error">
          {e}
        </p>
      ))}
    </label>
  );
}
export function Drawer({
  path,
  data,
  done,
  close,
}: {
  path: string;
  data: Workspace;
  done: (id?: number) => void;
  close: () => void;
}) {
  const [form, set] = useState<Schema>(),
    [error, fail] = useState(""),
    [busy, lock] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
    request<Schema>(path)
      .then(set)
      .catch((e) => fail(e.message));
  }, [path]);
  async function submit(body: FormData) {
    if (busy) return;
    lock(true);
    fail("");
    try {
      const answer = await request<Schema>(path, body, data.csrf);
      if (answer.ok) {
        done(answer.job);
        return;
      }
      set(answer);
      fail(answer.errors.join(" ") || "Check the highlighted fields.");
      dialog.current?.scrollTo(0, 0);
    } catch (e) {
      fail(String(e));
    } finally {
      lock(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
      aria-label={form?.title || "Edit"}
    >
      <div className="row">
        <h2>{form?.title || "Loading…"}</h2>
        <button aria-label="Close" onClick={close} disabled={busy}>
          <X />
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {form && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit(new FormData(e.currentTarget));
          }}
        >
          <p>{form.summary}</p>
          <datalist id="customer">
            {[...new Set(data.units?.map((u) => u.customer))].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </datalist>
          <datalist id="repair_code">
            {[...new Set(data.orders?.map((o) => o.code))].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </datalist>
          {Object.entries(form.hidden).map(([name, value]) => (
            <input key={name} type="hidden" name={name} value={value} />
          ))}
          {form.fields.map((f) => (
            <Input key={f.name} f={f} />
          ))}
          {form.lines && (
            <>
              <input
                type="hidden"
                name="form-TOTAL_FORMS"
                value={form.lines.length}
              />
              <input type="hidden" name="form-INITIAL_FORMS" value="0" />
              {form.lines.map((line, i) => (
                <section key={line[0].name} className="costLine">
                  <div className="row">
                    <b>Cost line {i + 1}</b>
                    {form.lines!.length > 1 && (
                      <button
                        type="button"
                        aria-label="Remove line"
                        onClick={() =>
                          set({
                            ...form,
                            lines: form.lines!.filter((row) => row !== line),
                          })
                        }
                      >
                        <Trash2 />
                      </button>
                    )}
                  </div>
                  {line.map((f) => (
                    <Input key={f.name} f={f} index={i} />
                  ))}
                </section>
              ))}
              <button
                type="button"
                disabled={form.lines.length >= 100}
                onClick={() =>
                  set({
                    ...form,
                    lines: [
                      ...form.lines!,
                      form.prototype!.map((f) => ({
                        ...f,
                        name: f.name.replace("__prefix__", String(Date.now())),
                      })),
                    ],
                  })
                }
              >
                <Plus />
                Add line
              </button>
            </>
          )}
          <footer>
            <button type="button" disabled={busy} onClick={close}>
              Cancel
            </button>
            <button className="primary" disabled={busy}>
              {busy ? "Saving…" : form.button}
            </button>
          </footer>
        </form>
      )}
    </dialog>
  );
}
