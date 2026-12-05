import { useRef, type ReactNode } from "react";

import { LegalLinksNav } from "./LegalLinksNav";

export function AppShell({
  header,
  children,
  showPublicLegalNav,
}: {
  header: ReactNode;
  children: ReactNode;
  showPublicLegalNav: boolean;
}) {
  const mainRef = useRef<HTMLElement>(null);
  return (
    <div className="app-shell">
      <a className="workspace-skip-link" href="#workspace-content" onClick={(event) => {
        event.preventDefault();
        mainRef.current?.focus();
      }}>Đến nội dung chính</a>
      <div className="shell-chrome">
        {header}
        {showPublicLegalNav ? <LegalLinksNav ariaLabel="Liên kết pháp lý công khai" className="legal-links legal-links-shell" /> : null}
      </div>
      <main className="workspace-root" id="workspace-content" ref={mainRef} tabIndex={-1}>{children}</main>
    </div>
  );
}
