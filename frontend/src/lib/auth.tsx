"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  api,
  ApiError,
  setCsrfToken,
  type AuthResponse,
} from "@/lib/api";

interface AuthState {
  session: AuthResponse | null;
  status: "loading" | "authenticated" | "anonymous";
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string, displayName: string) => Promise<void>;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<AuthResponse | null>(null);
  const [status, setStatus] = useState<AuthState["status"]>("loading");
  const router = useRouter();

  useEffect(() => {
    let cancelled = false;
    api
      .me()
      .then((data) => {
        if (cancelled) return;
        setCsrfToken(data.csrf_token);
        setSession(data);
        setStatus("authenticated");
      })
      .catch(() => {
        if (cancelled) return;
        setCsrfToken(null);
        setSession(null);
        setStatus("anonymous");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const data = await api.login({ email, password });
      setCsrfToken(data.csrf_token);
      setSession(data);
      setStatus("authenticated");
    },
    [],
  );

  const signUp = useCallback(
    async (email: string, password: string, displayName: string) => {
      const data = await api.register({ email, password, display_name: displayName });
      setCsrfToken(data.csrf_token);
      setSession(data);
      setStatus("authenticated");
    },
    [],
  );

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
    }
    setCsrfToken(null);
    setSession(null);
    setStatus("anonymous");
    router.push("/login");
  }, [router]);

  const refresh = useCallback(async () => {
    const data = await api.me();
    setCsrfToken(data.csrf_token);
    setSession(data);
    setStatus("authenticated");
  }, []);

  const value = useMemo(
    () => ({ session, status, signIn, signUp, signOut, refresh }),
    [session, status, signIn, signUp, signOut, refresh],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
