interface Param {
  name: string;
  type: string;
  default?: string;
  description: string;
}

export function APIParamTable({ params }: { params: Param[] }) {
  return (
    <div className="my-4 space-y-2">
      {params.map((p) => {
        const required = p.default === "(required)" || p.default === "required";
        return (
          <details
            key={p.name}
            className="rounded-md border border-fd-border bg-fd-card open:bg-fd-muted/30"
          >
            <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-2 text-sm">
              <code className="font-mono text-fd-foreground">{p.name}</code>
              <span
                className={`text-xs ${
                  required ? "text-red-500" : "text-fd-muted-foreground"
                }`}
              >
                {p.type}
              </span>
              {p.default && !required && (
                <span className="text-xs text-fd-muted-foreground">
                  = {p.default}
                </span>
              )}
              {required && (
                <span className="rounded bg-red-500/15 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-red-500">
                  required
                </span>
              )}
            </summary>
            <div className="border-t border-fd-border px-3 py-2 text-sm text-fd-muted-foreground">
              {p.description}
            </div>
          </details>
        );
      })}
    </div>
  );
}
