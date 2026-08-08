interface PickerFooterProps {
  /** Zero-based internally; rendered one-based for people and the URL. */
  page: number;
  pageCount: number;
  fetchStep: number;
  isFetchingMore: boolean;
  lastFetchedAt: number | null;
  onPrevious: () => void;
  onNext: () => void;
  onFetchMore: () => void;
  onRefresh: () => void;
}

/** Navigation and source freshness at the closing edge of the game list. */
export function PickerFooter({
  page,
  pageCount,
  fetchStep,
  isFetchingMore,
  lastFetchedAt,
  onPrevious,
  onNext,
  onFetchMore,
  onRefresh,
}: PickerFooterProps) {
  const hasNextPage = page < pageCount - 1;

  return (
    <nav className="picker-footer" aria-label="Game list pages">
      <div className="picker-pager">
        <button
          type="button"
          className="picker-page-action is-previous"
          onClick={onPrevious}
          disabled={page === 0}
        >
          <span aria-hidden="true">←</span>
          <span>Previous</span>
        </button>

        <span
          className="picker-page-count num"
          aria-label={`Page ${page + 1} of ${pageCount}`}
          aria-live="polite"
        >
          <span aria-hidden="true">
            <span className="picker-page-word">Page </span>
            {page + 1} / {pageCount}
          </span>
        </span>

        {hasNextPage ? (
          <button
            type="button"
            className="picker-page-action is-next"
            onClick={onNext}
          >
            <span>Next</span>
            <span aria-hidden="true">→</span>
          </button>
        ) : (
          <button
            type="button"
            className="picker-page-action is-next is-load-more"
            onClick={onFetchMore}
            disabled={isFetchingMore}
          >
            <span>{isFetchingMore ? "Loading…" : `Load ${fetchStep} more`}</span>
            {!isFetchingMore ? <span aria-hidden="true">→</span> : null}
          </button>
        )}
      </div>

      {lastFetchedAt !== null ? (
        <div className="picker-freshness">
          <span>
            Updated{" "}
            <time dateTime={new Date(lastFetchedAt).toISOString()}>
              {new Date(lastFetchedAt).toLocaleTimeString([], {
                hour: "numeric",
                minute: "2-digit",
              })}
            </time>
          </span>
          <button type="button" className="picker-refresh" onClick={onRefresh}>
            <span aria-hidden="true">↻</span>
            <span>Refresh</span>
          </button>
        </div>
      ) : null}
    </nav>
  );
}
