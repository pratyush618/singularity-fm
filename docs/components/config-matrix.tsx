interface Row {
  label: string;
  values: string[];
}

export function ConfigMatrix({
  columns,
  rows,
}: {
  columns: string[];
  rows: Row[];
}) {
  return (
    <div className="my-4 overflow-x-auto rounded-md border border-fd-border">
      <table className="w-full text-sm">
        <thead className="bg-fd-muted/50">
          <tr>
            <th className="px-3 py-2 text-left font-medium" />
            {columns.map((c) => (
              <th
                key={c}
                className="px-3 py-2 text-left font-medium text-fd-foreground"
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const allSame = row.values.every((v) => v === row.values[0]);
            return (
              <tr
                key={row.label}
                className="border-t border-fd-border"
              >
                <td className="px-3 py-2 font-mono text-fd-muted-foreground">
                  {row.label}
                </td>
                {row.values.map((val, i) => {
                  const different = !allSame && val !== row.values[0];
                  return (
                    <td
                      key={i}
                      className={`px-3 py-2 ${
                        different
                          ? "font-medium text-fd-primary"
                          : "text-fd-foreground"
                      }`}
                    >
                      {val}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
