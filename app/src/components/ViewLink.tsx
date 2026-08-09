import type { ReactNode } from "react";

interface ViewLinkProps {
  href: string;
  className: string;
  children: ReactNode;
  onNavigate: () => void;
  ariaLabel?: string;
  translate?: "yes" | "no";
}

/** A real link for browser affordances, with an in-app path for ordinary clicks. */
export function ViewLink({
  href,
  className,
  children,
  onNavigate,
  ariaLabel,
  translate,
}: ViewLinkProps) {
  return (
    <a
      href={href}
      className={className}
      aria-label={ariaLabel}
      translate={translate}
      onClick={(event) => {
        if (
          event.defaultPrevented ||
          event.button !== 0 ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey
        ) {
          return;
        }
        event.preventDefault();
        onNavigate();
      }}
    >
      {children}
    </a>
  );
}
