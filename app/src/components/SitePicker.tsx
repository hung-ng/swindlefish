import { useEffect, useRef, useState } from "react";
import type { Site } from "../useReview";

const SITES: ReadonlyArray<{ value: Site; label: string }> = [
  { value: "lichess", label: "Lichess" },
  { value: "chesscom", label: "chess.com" },
];

interface SitePickerProps {
  id: string;
  name: string;
  value: Site;
  disabled?: boolean;
  onChange: (site: Site) => void;
}

/** Two site choices in an app themed listbox with full keyboard navigation. */
export function SitePicker({
  id,
  name,
  value,
  disabled = false,
  onChange,
}: SitePickerProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const initialFocus = useRef<"first" | "last" | "selected">("selected");
  const menuId = `${id}-menu`;
  const selectedIndex = SITES.findIndex((site) => site.value === value);
  const selected = SITES[selectedIndex] ?? SITES[0];

  useEffect(() => {
    if (!open) return;

    const index =
      initialFocus.current === "first"
        ? 0
        : initialFocus.current === "last"
          ? SITES.length - 1
          : Math.max(selectedIndex, 0);
    optionRefs.current[index]?.focus();

    const closeOnOutsidePress = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", closeOnOutsidePress);
    return () => document.removeEventListener("pointerdown", closeOnOutsidePress);
  }, [open, selectedIndex]);

  function openAt(position: "first" | "last" | "selected") {
    if (disabled) return;
    initialFocus.current = position;
    setOpen(true);
  }

  function closeAndFocusTrigger() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  function focusOption(index: number) {
    const wrapped = (index + SITES.length) % SITES.length;
    optionRefs.current[wrapped]?.focus();
  }

  return (
    <div className="site-picker" ref={rootRef}>
      <label className="visually-hidden" htmlFor={id}>
        Site
      </label>
      <input type="hidden" name={name} value={value} />
      <button
        ref={triggerRef}
        id={id}
        type="button"
        className="site-picker-trigger"
        aria-label="Site"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={menuId}
        disabled={disabled}
        onClick={() => {
          if (open) closeAndFocusTrigger();
          else openAt("selected");
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            openAt("first");
          } else if (event.key === "ArrowUp") {
            event.preventDefault();
            openAt("last");
          } else if (event.key === "Escape" && open) {
            event.preventDefault();
            closeAndFocusTrigger();
          }
        }}
      >
        <span translate="no">{selected.label}</span>
        <svg
          className="site-picker-chevron"
          viewBox="0 0 16 16"
          width="16"
          height="16"
          aria-hidden="true"
        >
          <g className="site-picker-chevron-mark">
            <path d="m4 6 4 4 4-4" />
          </g>
        </svg>
      </button>

      {open ? (
        <div
          id={menuId}
          className="site-picker-menu"
          role="listbox"
          aria-label="Site"
        >
          {SITES.map((site, index) => (
            <button
              key={site.value}
              ref={(element) => {
                optionRefs.current[index] = element;
              }}
              type="button"
              role="option"
              aria-selected={site.value === value}
              className="site-picker-option"
              onClick={() => {
                onChange(site.value);
                closeAndFocusTrigger();
              }}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown") {
                  event.preventDefault();
                  focusOption(index + 1);
                } else if (event.key === "ArrowUp") {
                  event.preventDefault();
                  focusOption(index - 1);
                } else if (event.key === "Home") {
                  event.preventDefault();
                  focusOption(0);
                } else if (event.key === "End") {
                  event.preventDefault();
                  focusOption(SITES.length - 1);
                } else if (event.key === "Escape") {
                  event.preventDefault();
                  closeAndFocusTrigger();
                } else if (event.key === "Tab") {
                  setOpen(false);
                }
              }}
            >
              <span translate="no">{site.label}</span>
              {site.value === value ? (
                <span className="site-picker-check" aria-hidden="true">
                  ✓
                </span>
              ) : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
