import { createContext, useContext, useEffect, useRef, useState } from "react";
import { useAuth } from "./AuthContext";

const ChatSocketContext = createContext(null);

export function ChatSocketProvider({ children }) {
  const { user, loading } = useAuth();
  const [lastMessage, setLastMessage] = useState(null);
  const wsRef = useRef(null);

  useEffect(() => {
    if (loading || !user) {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      return undefined;
    }

    let token = null;
    try {
      token = localStorage.getItem("token");
    } catch {
      token = null;
    }
    if (!token) return undefined;

    const apiBase = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");
    const wsBase = apiBase.replace(/^http/, "ws");
    const socketUrl = wsBase + "/chat/ws?token=" + encodeURIComponent(token);
    const socket = new WebSocket(socketUrl);
    wsRef.current = socket;

    socket.onmessage = (event) => {
      try {
        setLastMessage(JSON.parse(event.data));
      } catch {
        // Ignore malformed or non-JSON socket messages.
      }
    };

    socket.onerror = () => {
      // The browser owns reconnect policy; logout and route changes close the socket.
    };

    return () => {
      socket.close();
      if (wsRef.current === socket) wsRef.current = null;
    };
  }, [user, loading]);

  return (
    <ChatSocketContext.Provider value={{ lastMessage }}>
      {children}
    </ChatSocketContext.Provider>
  );
}

export const useChatSocket = () => useContext(ChatSocketContext);
