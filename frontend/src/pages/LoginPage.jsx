import { useState } from "react";
import { useNavigate, Link, Navigate } from "react-router-dom";
import { login, getMe } from "../services/authService";
import { useAuth } from "../context/AuthContext";
import Input from "../components/Input";
import Button from "../components/Button";
import Alert from "../components/Alert";

export default function LoginPage() {
  const [form, setForm] = useState({ identifier: "", password: "" });
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const { loginUser, user, loading } = useAuth();
  const navigate = useNavigate();

  if (loading) {
    return <div className="min-h-[100dvh] flex items-center justify-center text-ink-muted">Checking your session…</div>;
  }
  if (user) return <Navigate to="/chats" replace />;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const authResponse = await login({
        identifier: form.identifier.trim(),
        password: form.password,
      });
      const token = authResponse.data?.access_token;
      if (!token) throw new Error("The server did not return an access token");

      // Validate the newly issued token and fetch its profile before persisting
      // either value. A failed /me request cannot leave a half-created session.
      const profileResponse = await getMe(token);
      loginUser(token, profileResponse.data);
      navigate("/chats", { replace: true });
    } catch (err) {
      setError(
        err.response?.data?.detail ||
          err.message ||
          "Login failed. Please check your details and try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-[100dvh] w-full flex flex-col items-center justify-center bg-parchment-100 px-4">
      <form onSubmit={handleSubmit} className="w-full max-w-sm mx-auto bg-parchment-050 border border-line rounded-lg p-6 flex flex-col gap-4">
        <div className="flex flex-col items-center mb-2">
          <img src="/logo.svg" alt="Retro Chat Logo" className="w-16 h-16 mb-2" />
          <h1 className="font-display font-bold text-2xl text-center">RETRO CHAT</h1>
        </div>
        {error && (
          <Alert type="error">
            <div>{error}</div>
            {error.toLowerCase().includes("verify your email") && (
              <div className="mt-2 text-xs">
                <Link
                  to="/verify-otp"
                  state={{ email: form.identifier.includes("@") ? form.identifier : "" }}
                  className="underline font-bold hover:text-ink"
                >
                  Click here to enter your verification code
                </Link>
              </div>
            )}
          </Alert>
        )}
        <Input label="Email or Username" required value={form.identifier} onChange={(e) => setForm({ ...form, identifier: e.target.value })} />
        <Input label="Password" type="password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <Button type="submit" disabled={submitting}>
          {submitting ? "Signing in…" : "Log In"}
        </Button>
        <div className="flex flex-col gap-2 mt-2">
          <Link to="/forgot-password" className="text-sm text-center text-ink-muted hover:text-accent-800 hover:underline">Forgot your password?</Link>
          <Link to="/register" className="text-sm text-center text-accent-800 hover:underline">New here? Create an account</Link>
        </div>
      </form>
    </div>
  );
}
