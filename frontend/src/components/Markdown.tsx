import ReactMarkdown from "react-markdown";

/** Chat-sized Markdown: tight spacing, no headings bigger than the text. */
export function Markdown({ children }: { children: string }) {
  return (
    <ReactMarkdown
      components={{
        p: (p) => <p className="my-1.5 first:mt-0 last:mb-0" {...p} />,
        ul: (p) => <ul className="my-1.5 list-disc space-y-0.5 pl-5" {...p} />,
        ol: (p) => <ol className="my-1.5 list-decimal space-y-0.5 pl-5" {...p} />,
        h1: (p) => <h3 className="mt-3 mb-1 font-semibold" {...p} />,
        h2: (p) => <h3 className="mt-3 mb-1 font-semibold" {...p} />,
        h3: (p) => <h4 className="mt-2 mb-1 font-semibold" {...p} />,
        blockquote: (p) => <blockquote className="my-2 border-l-2 border-indigo-300 pl-3 text-slate-600 dark:border-indigo-500/50 dark:text-slate-300" {...p} />,
        code: (p) => <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-xs dark:bg-slate-800" {...p} />,
        a: (p) => <a className="text-indigo-600 hover:underline dark:text-indigo-300" target="_blank" rel="noreferrer" {...p} />,
      }}
    >
      {children}
    </ReactMarkdown>
  );
}
