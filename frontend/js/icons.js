export const STAR_PATH = "M12 2.6l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.4 6.2 20.5l1.1-6.5L2.6 9.4l6.5-.9L12 2.6z";

export function starSvg(cls = "") {
  return `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${STAR_PATH}" fill="currentColor"/></svg>`;
}

const KIND_ICONS = {
  template: `<svg viewBox="0 0 24 24"><rect x="3.5" y="4" width="17" height="14" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><path d="M9.5 8.6l4.8 2.9-4.8 2.9V8.6z" fill="currentColor"/><path d="M8 20.5h8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`,
  html: `<svg viewBox="0 0 24 24"><path d="M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5M13.4 5.5l-2.8 13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  image: `<svg viewBox="0 0 24 24"><rect x="3.5" y="4.5" width="17" height="15" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="8.5" cy="9.5" r="1.8" fill="currentColor"/><path d="M5 17l4.2-4 3 2.8 2.6-2.4L19 17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  video: `<svg viewBox="0 0 24 24"><rect x="3" y="5" width="14" height="14" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><path d="M17 10l4-2.4v8.8L17 14" fill="currentColor"/><path d="M9.5 8.8l4.4 3.2-4.4 3.2V8.8z" fill="currentColor"/></svg>`,
  companion: `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="9" cy="10.5" r="1.4" fill="currentColor"/><circle cx="15" cy="10.5" r="1.4" fill="currentColor"/><path d="M8.6 14.2q3.4 3 6.8 0" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`,
};

export function kindIcon(kind) {
  return KIND_ICONS[kind] || KIND_ICONS.companion;
}

const OUTFIT_ICONS = {
  none: `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2" stroke-dasharray="3 3"/><path d="M8.5 15.5l7-7" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`,
  dino_hat: `<svg viewBox="0 0 24 24"><path d="M4 17c0-7 4-11 8-11s8 4 8 11c-3-1.8-13-1.8-16 0z" fill="currentColor" opacity=".85"/><path d="M8 7l1.5-3.5L12 6l2.5-3.5L16 7" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><circle cx="9.2" cy="12.2" r="1.2" fill="#fff"/><circle cx="14.8" cy="12.2" r="1.2" fill="#fff"/></svg>`,
  space_helmet: `<svg viewBox="0 0 24 24"><circle cx="12" cy="11" r="7.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M5 18.5c2 2 12 2 14 0" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/><path d="M8 8.5c1-1.4 2.4-2.2 4-2.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" opacity=".6"/></svg>`,
  magic_hat: `<svg viewBox="0 0 24 24"><path d="M8 4.5L4 18.5h16L16 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M3.5 18.5h17" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/><path d="M12 8l1 2 2 .3-1.5 1.4.4 2.1-1.9-1-1.9 1 .4-2.1L9 10.3l2-.3 1-2z" fill="currentColor"/></svg>`,
  doctor_glasses: `<svg viewBox="0 0 24 24"><circle cx="7.2" cy="12" r="3.8" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="16.8" cy="12" r="3.8" fill="none" stroke="currentColor" stroke-width="2"/><path d="M11 12h2M3.4 10.4L2 9M20.6 10.4L22 9" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`,
  crown: `<svg viewBox="0 0 24 24"><path d="M4 17.5L3 7l5 4 4-6.5L16 11l5-4-1 10.5z" fill="currentColor" opacity=".9"/><path d="M4.5 20h15" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`,
};

export function outfitIcon(id) {
  return OUTFIT_ICONS[id] || OUTFIT_ICONS.none;
}

export const PLAY_ICON = `<svg viewBox="0 0 24 24"><path d="M8 5.5l11 6.5-11 6.5v-13z" fill="currentColor"/></svg>`;
export const PAUSE_ICON = `<svg viewBox="0 0 24 24"><rect x="6.5" y="5.5" width="4" height="13" rx="1.4" fill="currentColor"/><rect x="13.5" y="5.5" width="4" height="13" rx="1.4" fill="currentColor"/></svg>`;

export function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
