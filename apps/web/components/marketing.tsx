import Link from "next/link";
import { Logo } from "./shell";

export function SiteHeader() {
  return (
    <header className="border-b border-line dark:border-line-d">
      <nav aria-label="Site" className="mx-auto flex max-w-6xl items-center gap-6 px-5 py-3 text-sm">
        <Link href="/"><Logo /></Link>
        <Link className="hidden hover:underline sm:inline" href="/#how">Product</Link>
        <Link className="hidden hover:underline sm:inline" href="/security">Security</Link>
        <a className="hidden hover:underline sm:inline" href="https://github.com/sage0fsixpath/codevow#readme">Documentation</a>
        <div className="ml-auto flex items-center gap-4">
          <Link className="hover:underline" href="/signin">Sign in</Link>
          <Link className="rounded bg-ink px-3 py-1.5 font-medium text-white dark:bg-white dark:text-ink" href="/#install">Get started</Link>
        </div>
      </nav>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="border-t border-line dark:border-line-d">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-5 py-8 text-sm text-slate dark:text-slate-d">
        <Logo />
        <span>Know what breaks before you ship.</span>
        <Link className="hover:underline" href="/security">Security and disclosure</Link>
        <a className="hover:underline" href="https://github.com/sage0fsixpath/codevow">Source</a>
        <a className="hover:underline" href="https://github.com/sage0fsixpath/codevow/blob/main/LICENSE">Apache-2.0</a>
        <span className="ml-auto font-mono text-xs">0.1.0 · alpha</span>
      </div>
    </footer>
  );
}
