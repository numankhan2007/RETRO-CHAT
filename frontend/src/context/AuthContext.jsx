import { createContext, useContext, useEffect, useState } from "react";
import { getMe } from "../services/authService";

const AuthContext = createContext(null);

function readToken() {
  try {
    return localStorage.getItem("token");
  } catch {
    return null;
  }
}

function clearStoredSession() {
  try {
    localStorage.removeItem("token");
    localStorage.removeItem("user_cache");
  } catch {
    // Ignore unavailable browser storage.
  }
}

function safeStorageSet(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Keep the authenticated session in memory if storage is unavailable.
  }
}

export function AuthProvider({ children }) {
  const [user, setUserState] = useState(null);
  const [loading, setLoading] = useState(() => Boolean(readToken()));

  useEffect(() => {
    let active = true;
    const token = readToken();

    if (!token) {
      setLoading(false);
      return () => {
        active = false;
      };
    }

    // Cached profile data is never treated as proof of authentication.
    getMe(token)
      .then((response) => {
        if (!active) return;
        setUserState(response.data);
        safeStorageSet("user_cache", JSON.stringify(response.data));
      })
      .catch(() => {
        if (!active) return;
        clearStoredSession();
        setUserState(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const loginUser = (token, userData) => {
    if (!token || !userData) {
      throw new Error("A validated access token and user profile are required");
    }
    safeStorageSet("token", token);
    safeStorageSet("user_cache", JSON.stringify(userData));
    setUserState(userData);
  };

  const logout = () => {
    clearStoredSession();
    setUserState(null);
  };

  const setAndCacheUser = (newUser) => {
    setUserState(newUser);
    if (newUser) safeStorageSet("user_cache", JSON.stringify(newUser));
    else {
      try { localStorage.removeItem("user_cache"); } catch { /* ignore */ }
    }
  };

  useEffect(() => {
    if (loading) return;

    try {
      if (user?.accent_color) {
        document.documentElement.setAttribute("data-theme", user.accent_color);
        localStorage.setItem("retro_theme", user.accent_color);
      } else if (!user) {
        document.documentElement.removeAttribute("data-theme");
        localStorage.removeItem("retro_theme");
      }

      if (user?.font_choice) {
        document.documentElement.setAttribute("data-font", user.font_choice);
        localStorage.setItem("retro_font", user.font_choice);
      } else if (!user) {
        document.documentElement.removeAttribute("data-font");
        localStorage.removeItem("retro_font");
      }
    } catch {
      // Theme persistence is optional and must not break authentication.
    }
  }, [user, loading]);

  return (
    <AuthContext.Provider
      value={{ user, setUser: setAndCacheUser, loginUser, logout, loading }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
