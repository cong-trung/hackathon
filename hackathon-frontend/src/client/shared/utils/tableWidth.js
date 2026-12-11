// Column sizes are expressed in tenths of vw (85 = 8.5vw), so tables scale with the viewport,
// the font scale and the table zoom. Pixel floors (`meta.minPx`) follow text size via
// `--table-text-zoom`, not density zoom, so compact mode does not shrink floors below text width.
// Tables should set `defaultColumn: { minSize: 0 }` so TanStack's default minSize (20) does not
// clamp narrow columns.
export const vw = (tenths) => `calc(${tenths / 10}vw * var(--font-scale, 1) * var(--table-zoom, 1))`;

const px = (value) => `calc(${value}px * var(--font-scale, 1) * var(--table-text-zoom, 1))`;

/** Width expression of one column: its vw size, floored by `meta.minPx` when set. */
export function columnWidth(column) {
    const size = vw(column.getSize());
    const minPx = column.columnDef.meta?.minPx;
    return minPx ? `max(${px(minPx)}, ${size})` : size;
}

/** Total table width: the sum of all column width expressions. */
export function tableWidth(leafColumns) {
    if (!leafColumns.length) return '0px';
    return `calc(${leafColumns.map(columnWidth).join(' + ')})`;
}

/** Fixed width style; frozen columns get a sticky `left` equal to the widths before them. */
export function vwColumnStyle(column, isFrozen, leafColumns = []) {
    const width = columnWidth(column);
    const style = { width, minWidth: width, maxWidth: width };
    if (isFrozen) {
        const index = leafColumns.findIndex((leaf) => leaf.id === column.id);
        style.left = index > 0
            ? `calc(${leafColumns.slice(0, index).map(columnWidth).join(' + ')})`
            : '0px';
    }
    return style;
}
