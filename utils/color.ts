/**
 * Converts a named or hex color to an rgba() string.
 * Used by ListFadeOverlay and LinearGradient components.
 */
export function colorToRgba(color: string, alpha: number): string {
	if (color === "white") return `rgba(255, 255, 255, ${alpha})`;
	if (color === "black") return `rgba(0, 0, 0, ${alpha})`;
	const hex = color.replace("#", "");
	const r = parseInt(hex.slice(0, 2), 16);
	const g = parseInt(hex.slice(2, 4), 16);
	const b = parseInt(hex.slice(4, 6), 16);
	return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}
