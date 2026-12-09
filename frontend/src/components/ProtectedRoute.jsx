import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();

  if (loading) {
    return <div className="min-h-[40vh] p-6 flex items-center justify-center text-ink-muted">Checking your session…</div>;
  }

  if (!user) return <Navigate to="/login" replace />;
  return children;
}
