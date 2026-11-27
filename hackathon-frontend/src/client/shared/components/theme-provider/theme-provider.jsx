import { createContext, useContext, useState } from 'react';

const ThemeProviderContext = createContext(null);
const themes = ['midnight', 'intel-light', 'intel-dark'];

// Text scale presets. The factor multiplies the 16px root size, so every
// rem-based size in the UI (text and spacing) grows together and stays
// consistent across tabs. Values are strings because the menu radios use them.
export const fontScales = [
  { value: '0.9375', label: 'Compact' },
  { value: '1.125', label: 'Default' },
  { value: '1.25', label: 'Comfortable' },
  { value: '1.4', label: 'Large' },
];
const scaleValues = fontScales.map((option) => option.value);
const defaultScale = '1.125';

// Table row density presets, applied as data-density on <html>. Tables read the
// CSS vars this sets (row padding, row/subheader heights, long-text line clamp).
export const tableDensities = [
  { value: 'comfortable', label: 'Comfortable' },
  { value: 'compact', label: 'Compact' },
];
const densityValues = tableDensities.map((option) => option.value);
const defaultDensity = 'comfortable';

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  document.documentElement.classList.toggle('dark', theme !== 'intel-light');
}

function applyFontScale(scale) {
  document.documentElement.style.setProperty('--font-scale', scale);
}

function applyDensity(density) {
  document.documentElement.dataset.density = density;
}

function initialDensity() {
  try {
    const saved = localStorage.getItem('qm:table-density');
    if (densityValues.includes(saved)) return saved;
  } catch {
    // Fall through to the default when storage is unavailable.
  }
  return defaultDensity;
}

function initialFontScale() {
  try {
    const saved = localStorage.getItem('qm:font-scale');
    if (scaleValues.includes(saved)) return saved;
  } catch {
    // Fall through to the default when storage is unavailable.
  }
  return defaultScale;
}

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(() => {
    const initial = document.documentElement.dataset.theme;
    return themes.includes(initial) ? initial : 'midnight';
  });
  const [fontScale, setFontScaleState] = useState(initialFontScale);
  const [tableDensity, setDensityState] = useState(initialDensity);

  const value = {
    theme,
    setTheme: (nextTheme) => {
      if (!themes.includes(nextTheme)) return;
      applyTheme(nextTheme);
      setTheme(nextTheme);
      try {
        localStorage.setItem('qm:theme', nextTheme);
      } catch {
        // The current selection still applies when storage is unavailable.
      }
    },
    fontScale,
    fontScales,
    setFontScale: (nextScale) => {
      if (!scaleValues.includes(nextScale)) return;
      applyFontScale(nextScale);
      setFontScaleState(nextScale);
      try {
        localStorage.setItem('qm:font-scale', nextScale);
      } catch {
        // The current selection still applies when storage is unavailable.
      }
    },
    tableDensity,
    tableDensities,
    setTableDensity: (nextDensity) => {
      if (!densityValues.includes(nextDensity)) return;
      applyDensity(nextDensity);
      setDensityState(nextDensity);
      try {
        localStorage.setItem('qm:table-density', nextDensity);
      } catch {
        // The current selection still applies when storage is unavailable.
      }
    },
  };

  return (
    <ThemeProviderContext.Provider value={value}>
      {children}
    </ThemeProviderContext.Provider>
  );
}

export const useTheme = () => {
  const context = useContext(ThemeProviderContext);

  if (context === undefined) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }

  return context;
};
