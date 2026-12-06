import { useEffect, useState } from "react";
import type { ThemePref } from "../types";

const KEY = "sophia-theme";
function read(): ThemePref {
  try { const v = localStorage.getItem(KEY); if (v === "light" || v === "dark") return v; } catch { /* sem storage */ }
  return "auto";
}

export function useTheme() {
  const [theme, setTheme] = useState<ThemePref>(read);
  useEffect(() => {
    const el = document.documentElement;
    if (theme === "auto") el.removeAttribute("data-theme"); else el.setAttribute("data-theme", theme);
    try { localStorage.setItem(KEY, theme); } catch { /* sem storage */ }
  }, [theme]);
  return { theme, setTheme };
}
