/**
 * Mermaid theming, derived from the design tokens in `app/global.css`.
 *
 * The palette has exactly one home: the CSS custom properties. Mermaid bakes
 * colors into the SVG it emits and cannot read CSS variables itself, so this
 * module resolves the tokens off `<html>` at render time and maps them onto
 * Mermaid's configuration surface. Restyling the site therefore restyles the
 * diagrams — there is no second copy of the palette to keep in step.
 *
 * The one thing that does live here is the semantic *role* palette (`:::app`,
 * `:::failed`, …). Those colors are diagram-only — nothing else on the site
 * uses them — so CSS would be an indirection with no second reader.
 */

export type DiagramTheme = "dark" | "light";

// --- tokens resolved from CSS -----------------------------------------------

/** Diagram surface tokens → the CSS custom property each one reads. */
const TOKEN_VARS = {
  /** Default node fill. */
  surface: "--panel2",
  /** Alternating rows, notes, activation bars. */
  surfaceAlt: "--panel3",
  /** Subgraph/cluster interior. */
  surfaceDeep: "--bg-soft",
  /** Edge-label backing, so labels stay legible where they cross a line. */
  canvas: "--panel",
  border: "--dg-border",
  edge: "--dim",
  text: "--txt",
  textSoft: "--txt2",
  /** Actor/note accent — the brand green at the contrast the theme needs. */
  accent: "--dg-accent",
  clusterBorder: "--turquoise",
  warn: "--amber",
} as const;

type TokenName = keyof typeof TOKEN_VARS;
type Tokens = Partial<Record<TokenName, string>>;

// getComputedStyle forces style resolution, so cache per theme; the tokens only
// change when the stylesheet does, which means a reload.
const tokenCache = new Map<DiagramTheme, Tokens>();

/**
 * Read the token values currently in effect on `<html>`.
 *
 * Missing or empty properties are omitted rather than defaulted, so Mermaid
 * falls back to its own theme value instead of a hardcoded guess that could
 * silently disagree with the stylesheet.
 */
function readTokens(theme: DiagramTheme): Tokens {
  const cached = tokenCache.get(theme);
  if (cached) {
    return cached;
  }
  const tokens: Tokens = {};
  if (typeof document !== "undefined") {
    const style = getComputedStyle(document.documentElement);
    for (const [name, property] of Object.entries(TOKEN_VARS)) {
      const value = style.getPropertyValue(property).trim();
      if (value) {
        tokens[name as TokenName] = value;
      }
    }
  }
  tokenCache.set(theme, tokens);
  return tokens;
}

/** Drop keys whose value is undefined so Mermaid applies its own default. */
function defined<T extends Record<string, unknown>>(record: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(record).filter(([, value]) => value !== undefined),
  ) as Partial<T>;
}

/**
 * Map the tokens onto Mermaid's theme variables.
 *
 * Mermaid spreads its color surface across flowchart, sequence, state, gantt
 * and ER variables that each need naming individually — hence the breadth.
 */
export function diagramThemeVariables(theme: DiagramTheme) {
  const t = readTokens(theme);
  const hue = HUES[theme];
  const dark = theme === "dark";
  return defined({
    darkMode: dark,
    background: "transparent",

    // flowchart / shared
    primaryColor: t.surface,
    primaryTextColor: t.text,
    primaryBorderColor: t.border,
    lineColor: t.edge,
    secondaryColor: t.surfaceAlt,
    tertiaryColor: t.canvas,
    mainBkg: t.surface,
    nodeBkg: t.surface,
    nodeBorder: t.border,
    nodeTextColor: t.text,
    clusterBkg: t.surfaceDeep,
    clusterBorder: t.clusterBorder,
    edgeLabelBackground: t.canvas,
    labelBackground: t.canvas,
    titleColor: t.text,
    labelTextColor: t.text,
    textColor: t.text,
    altBackground: t.surfaceAlt,

    // notes / errors
    noteBkgColor: t.surfaceAlt,
    noteTextColor: t.text,
    noteBorderColor: t.accent,
    // A tinted surface, not the raw danger token — this is a fill behind text.
    errorBkgColor: hue.red.fill,
    errorTextColor: hue.red.text,

    // sequence
    actorBkg: t.surface,
    actorBorder: t.accent,
    actorTextColor: t.text,
    actorLineColor: t.edge,
    signalColor: t.text,
    signalTextColor: t.text,
    // The sequence badge circle is filled with signalColor, so its label has to
    // be the inverse of the body text or it disappears into the disc.
    sequenceNumberColor: t.surfaceDeep,
    labelBoxBkgColor: t.surface,
    labelBoxBorderColor: t.border,
    loopTextColor: t.text,
    activationBkgColor: t.surfaceAlt,
    activationBorderColor: t.edge,

    // state
    transitionColor: t.edge,
    transitionLabelColor: t.text,
    stateLabelColor: t.text,
    stateBkg: t.surface,
    compositeBackground: t.surfaceDeep,
    compositeTitleBackground: t.surfaceAlt,
    compositeBorder: t.border,
    altSectionBkgColor: t.canvas,

    // entity-relationship
    attributeBackgroundColorOdd: t.surface,
    attributeBackgroundColorEven: t.canvas,

    // gantt
    sectionBkgColor: t.canvas,
    sectionBkgColor2: t.surface,
    taskBkgColor: hue.green.fill,
    taskTextColor: t.text,
    taskTextLightColor: t.text,
    taskTextOutsideColor: t.textSoft,
    taskBorderColor: hue.green.stroke,
    activeTaskBkgColor: hue.teal.fill,
    activeTaskBorderColor: hue.teal.stroke,
    doneTaskBkgColor: hue.subtle.fill,
    doneTaskBorderColor: hue.subtle.stroke,
    critBkgColor: hue.red.fill,
    critBorderColor: hue.red.stroke,
    gridColor: t.border,
    todayLineColor: t.warn,
  });
}

/**
 * Selectors Mermaid's theme variables do not reach: ER entity boxes, subgraph
 * clusters, unstyled ("default") flowchart nodes and classDiagram members.
 */
export function diagramThemeCss(theme: DiagramTheme): string {
  const t = readTokens(theme);
  const rule = (selector: string, body: string) =>
    // Skip the rule entirely when a token is missing, rather than emitting
    // `fill: undefined` and having Mermaid paint it black.
    body.includes("undefined") ? "" : `${selector}{${body}}`;

  return [
    rule(".er.entityBox", `fill:${t.surface}!important;stroke:${t.border}!important`),
    rule(".er.entityLabel", `fill:${t.text}!important`),
    rule(".er.attributeBoxOdd", `fill:${t.surface}!important`),
    rule(".er.attributeBoxEven", `fill:${t.canvas}!important`),
    rule(".er .attribute-text, .er text", `fill:${t.text}!important`),
    rule(".er.relationshipLabel, .er.relationshipLabelBox", `fill:${t.text}!important`),
    rule(".er.relationshipLabelBox + text", `fill:${t.canvas}!important`),
    rule(".cluster rect", `fill:${t.surfaceDeep}!important;stroke:${t.clusterBorder}!important`),
    rule(
      ".cluster .nodeLabel, .cluster span, .cluster text",
      `fill:${t.text}!important;color:${t.text}!important`,
    ),
    rule(
      ".node.default rect, .node.default polygon, .node.default path",
      `fill:${t.surface}!important;stroke:${t.border}!important`,
    ),
    rule(
      ".node.default .nodeLabel, .node.default span, .node.default text",
      `fill:${t.text}!important;color:${t.text}!important`,
    ),
    rule(".classGroup rect", `fill:${t.surface}!important;stroke:${t.border}!important`),
    rule(".classGroup text, .classGroup .title", `fill:${t.text}!important`),
    rule(".classGroup line", `stroke:${t.border}!important`),
  ]
    .filter(Boolean)
    .join("\n");
}

// --- semantic role palette ---------------------------------------------------

interface Hue {
  fill: string;
  stroke: string;
  text: string;
}

type HueName = "green" | "turquoise" | "teal" | "violet" | "amber" | "red" | "neutral" | "subtle";

/**
 * The hues a diagram node can take. Diagram-only colors, tuned for contrast
 * against the node fill rather than against the page background — which is why
 * they are not the site's `--brand`/`--cyan`/… tokens.
 */
const HUES: Record<DiagramTheme, Record<HueName, Hue>> = {
  dark: {
    green: { fill: "#14301e", stroke: "#3bbf72", text: "#86e3aa" },
    turquoise: { fill: "#0e2b29", stroke: "#40e0d0", text: "#8ceade" },
    teal: { fill: "#0e2b29", stroke: "#29b8a8", text: "#6fd6cb" },
    violet: { fill: "#241a33", stroke: "#a78bfa", text: "#c9b6ff" },
    amber: { fill: "#33270f", stroke: "#ffb86b", text: "#ffd29c" },
    red: { fill: "#331a1c", stroke: "#ff6b6b", text: "#ff9d9d" },
    neutral: { fill: "#13131d", stroke: "#5c5c70", text: "#c3c2d4" },
    subtle: { fill: "#181824", stroke: "#3a3a48", text: "#9a9ab0" },
  },
  light: {
    green: { fill: "#dcf5e6", stroke: "#10a152", text: "#0a5e30" },
    turquoise: { fill: "#d4efeb", stroke: "#0d9e8f", text: "#08544c" },
    teal: { fill: "#d4efeb", stroke: "#0d9488", text: "#0a5a52" },
    violet: { fill: "#ede7fb", stroke: "#7c3aed", text: "#4c1d95" },
    amber: { fill: "#f7ead4", stroke: "#c2410c", text: "#7a2e0a" },
    red: { fill: "#fbe3e3", stroke: "#dc2626", text: "#911b1b" },
    neutral: { fill: "#f2efe7", stroke: "#8b877a", text: "#35332c" },
    subtle: { fill: "#ece9e1", stroke: "#bdb9ab", text: "#5c5849" },
  },
};

interface Role {
  hue: HueName;
  /** Override the hue's fill, e.g. an outline-only placeholder. */
  fill?: string;
  /** Extra `classDef` props, e.g. a dashed border for nested/terminal nodes. */
  extra?: string;
}

/**
 * Every class a chart may name after `:::`. Extend the vocabulary here rather
 * than writing a `classDef` in an MDX file — `applyDiagramTheme()` strips those
 * so a chart cannot pin a color that survives a theme switch.
 *
 * The architecture roles are Singularity's; the state roles are the vocabulary
 * shared with the Taskito docs, so charts move between the two sites unchanged.
 * Several names intentionally share a hue — they read better at the call site.
 */
const ROLES: Record<string, Role> = {
  // architecture
  app: { hue: "green" },
  service: { hue: "green" },
  api: { hue: "green" },
  core: { hue: "green" },
  client: { hue: "turquoise" },
  user: { hue: "turquoise" },
  external: { hue: "turquoise" },
  rpc: { hue: "teal" },
  remote: { hue: "teal" },
  infra: { hue: "violet" },
  db: { hue: "violet" },
  cache: { hue: "violet" },
  broker: { hue: "violet" },
  queue: { hue: "violet" },
  worker: { hue: "amber" },
  celery: { hue: "amber" },
  task: { hue: "amber" },
  cli: { hue: "neutral" },
  placeholder: { hue: "neutral", fill: "none", extra: "stroke-dasharray:5" },

  // states
  success: { hue: "green" },
  done: { hue: "green" },
  ok: { hue: "green" },
  complete: { hue: "green" },
  completed: { hue: "green" },
  source: { hue: "green" },
  pass: { hue: "green" },
  failed: { hue: "red" },
  fail: { hue: "red" },
  error: { hue: "red" },
  dead: { hue: "red" },
  skipped: { hue: "subtle" },
  skip: { hue: "subtle" },
  cancelled: { hue: "subtle" },
  canceled: { hue: "subtle" },
  waiting: { hue: "amber" },
  pending: { hue: "amber" },
  queued: { hue: "amber" },
  gate: { hue: "amber" },
  approval: { hue: "amber" },
  active: { hue: "teal" },
  run: { hue: "teal" },
  running: { hue: "teal" },
  current: { hue: "teal" },
  sink: { hue: "teal" },
  info: { hue: "teal" },
  sub: { hue: "teal", extra: "stroke-dasharray:5" },
  comp: { hue: "teal", extra: "stroke-dasharray:5" },
  compensation: { hue: "teal", extra: "stroke-dasharray:5" },
  terminal: { hue: "neutral", extra: "stroke-dasharray:4" },
};

// The definitions are identical for every chart in a theme, so build the block
// once instead of per diagram.
const classDefCache = new Map<DiagramTheme, string>();

function semanticClassDefs(theme: DiagramTheme): string {
  const cached = classDefCache.get(theme);
  if (cached) {
    return cached;
  }
  const hues = HUES[theme];
  const block = Object.entries(ROLES)
    .map(([name, role]) => {
      const hue = hues[role.hue];
      const props = [
        `fill:${role.fill ?? hue.fill}`,
        `stroke:${hue.stroke}`,
        `color:${hue.text}`,
        "stroke-width:2px",
        role.extra,
      ]
        .filter(Boolean)
        .join(",");
      return `classDef ${name} ${props}`;
    })
    .join("\n");
  classDefCache.set(theme, block);
  return block;
}

// Only flowcharts support `classDef`/`:::`. Injecting into sequence/er/state/etc.
// would be a parse error, so those charts keep their body untouched.
function isFlowchart(body: string): boolean {
  const first = body.trim().split(/\s+/, 1)[0]?.toLowerCase();
  return first === "graph" || first === "flowchart";
}

/** A chart may open with a `---` YAML block carrying per-diagram config. */
const FRONTMATTER = /^---\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/;

/**
 * Config keys an author must not pin. Mermaid applies a chart's own front
 * matter *over* `initialize()`, so a pinned theme survives the site's theme
 * toggle — a chart pinned to `theme: dark` keeps its dark edge-label fill on
 * the light site, where it reads as a black box.
 */
const PINNED_THEME_KEYS = new Set(["theme", "themeVariables", "themeCSS", "darkMode"]);

const MAPPING_KEY = /^([ \t]*)([A-Za-z_][\w-]*)[ \t]*:/;

/** True once the block holds at least one key with an actual value. */
const HAS_VALUE = /:[ \t]*\S/;

/**
 * Remove the theme keys — and any nested block they own — from a chart's front
 * matter, leaving layout and other per-diagram settings in place.
 */
function stripPinnedTheme(yaml: string): string {
  const kept: string[] = [];
  let skipDeeperThan: number | null = null;

  for (const line of yaml.split("\n")) {
    const indent = line.length - line.trimStart().length;
    if (skipDeeperThan !== null) {
      // Blank lines and anything more indented still belong to the dropped key.
      if (line.trim() === "" || indent > skipDeeperThan) {
        continue;
      }
      skipDeeperThan = null;
    }
    const key = MAPPING_KEY.exec(line);
    if (key && PINNED_THEME_KEYS.has(key[2])) {
      skipDeeperThan = indent;
      continue;
    }
    kept.push(line);
  }
  return kept.join("\n").trim();
}

const CLASSDEF_LINE = /^[ \t]*classDef[ \t].*$/gm;

/**
 * Normalize a chart to the central theme.
 *
 * Author styling is treated as advisory and removed — pinned theme config in
 * the front matter, and `classDef`s in the body — then the theme-aware role
 * palette is appended. A chart therefore names roles (`API:::app`) and the
 * colors come from here, so a theme switch can never leave one behind.
 */
export function applyDiagramTheme(chart: string, theme: DiagramTheme): string {
  const source = chart.trim();
  const matched = FRONTMATTER.exec(source);
  const body = matched ? source.slice(matched[0].length) : source;

  let header = "";
  if (matched) {
    const config = stripPinnedTheme(matched[1]);
    // Drop a block left holding only bare parent keys (e.g. a lone `config:`),
    // which Mermaid's parser rejects.
    header = HAS_VALUE.test(config) ? `---\n${config}\n---\n` : "";
  }

  if (!isFlowchart(body)) {
    return `${header}${body}`;
  }
  const stripped = body
    .replace(CLASSDEF_LINE, "")
    .replace(/\n{3,}/g, "\n\n")
    .trimEnd();
  return `${header}${stripped}\n${semanticClassDefs(theme)}\n`;
}
