interface ExceptionNode {
  name: string;
  description: string;
  children?: ExceptionNode[];
}

export function ExceptionHierarchy({ root }: { root: ExceptionNode }) {
  return (
    <div className="my-4 rounded-md border border-fd-border bg-fd-card p-4">
      <div className="flex items-baseline gap-3 pb-2">
        <code className="font-semibold text-fd-foreground">{root.name}</code>
        <span className="text-sm text-fd-muted-foreground">{root.description}</span>
      </div>
      {root.children && root.children.length > 0 && (
        <ul className="mt-2 space-y-1 border-l border-fd-border pl-4">
          {root.children.map((child) => (
            <li key={child.name} className="flex items-baseline gap-3 pl-2">
              <code className="text-fd-foreground">{child.name}</code>
              <span className="text-sm text-fd-muted-foreground">{child.description}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
