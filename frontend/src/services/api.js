import axios from "axios";

const configuredBaseUrl =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const api = axios.create({
  baseURL: configuredBaseUrl.replace(/\/+$/, ""),
  timeout: 15000,
  headers: { Accept: "application/json" },
});

api.interceptors.request.use((config) => {
  try {
    const token = localStorage.getItem("token");
    if (token) {
      config.headers = config.headers || {};
      config.headers.Authorization = \`Bearer \${token}\`;
    }
  } catch {
    // Storage can be unavailable in privacy-restricted browser contexts.
  }
  return config;
});

export default api;
