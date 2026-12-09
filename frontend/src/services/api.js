import axios from "axios";

const configuredBaseUrl =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const api = axios.create({
  baseURL: configuredBaseUrl.replace(/\/+$/, ""),
  timeout: 15000,
  headers: { Accept: "application/json" },
});

api.interceptors.request.use((config) => {
  // An explicit Authorization header (e.g. the fresh token during login)
  // must take precedence over a potentially stale token in localStorage.
  const hasExplicitAuthorization =
    config.headers?.Authorization || config.headers?.authorization;

  if (!hasExplicitAuthorization) {
    try {
      const token = localStorage.getItem("token");
      if (token) {
        config.headers = config.headers || {};
        config.headers.Authorization = "Bearer " + token;
      }
    } catch {
      // Storage can be unavailable in privacy-restricted browser contexts.
    }
  }
  return config;
});

export default api;
