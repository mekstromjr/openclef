/**
 * Follows the page's zoom (visualViewport) while a viewer is on screen
 * (openclef#109). `zoom.zoomed` is what the viewer reads; `zoom.viewport`
 * is where the visible part of the page is, for the reset button.
 */
import { cappedViewport, zoomedIn } from './page-zoom';

export const zoom = $state<{
  zoomed: boolean;
  viewport: { offsetLeft: number; offsetTop: number; width: number; scale: number };
}>({ zoomed: false, viewport: { offsetLeft: 0, offsetTop: 0, width: 0, scale: 1 } });

function read() {
  const v = typeof window !== 'undefined' ? window.visualViewport : null;
  if (!v) return;
  zoom.zoomed = zoomedIn(v.scale);
  zoom.viewport = { offsetLeft: v.offsetLeft, offsetTop: v.offsetTop, width: v.width, scale: v.scale };
}

/** Start following the zoom; the returned function stops. */
export function followZoom(): () => void {
  const v = typeof window !== 'undefined' ? window.visualViewport : null;
  if (!v) return () => {};
  read();
  v.addEventListener('resize', read);
  v.addEventListener('scroll', read);
  return () => {
    v.removeEventListener('resize', read);
    v.removeEventListener('scroll', read);
    zoom.zoomed = false;
  };
}

/** Back to normal size: cap the zoom for a moment, then restore the page's
 * own viewport settings so pinching works again outside the viewer. */
export function resetZoom() {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="viewport"]');
  if (!meta) return;
  const original = meta.content;
  meta.content = cappedViewport(original);
  setTimeout(() => {
    meta.content = original;
    read();
  }, 300);
}
