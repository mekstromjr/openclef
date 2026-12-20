/**
 * Follows the page's zoom (visualViewport) while a viewer is on screen
 * (openclef#109). `zoom.zoomed` is what the viewer reads; `zoom.viewport`
 * is where the visible part of the page is, for the hint.
 *
 * A page can't undo the browser's zoom: Safari ignores a viewport
 * maximum-scale for that (checked in iPad Simulator Safari), so the way back
 * is a pinch, which the viewer lets through while zoomed.
 */
import { zoomedIn } from './page-zoom';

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
