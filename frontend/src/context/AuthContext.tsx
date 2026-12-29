import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  api,
  clearStoredToken,
  getStoredToken,
  setStoredToken,
} from "../services/api";
import type { AuthUser, TokenResponse, UserRole } from "../types";

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<AuthUser>;
  register: (payload: {
    username: string;
    display_name: string;
    password: string;
    role?: UserRole;
  }) => Promise<AuthUser>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const refreshUser = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await api.getMe();
      setUser(me);
    } catch {
      clearStoredToken();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    const onUnauthorized = () => {
      clearStoredToken();
      setUser(null);
    };
    window.addEventListener("sightguard:unauthorized", onUnauthorized);
    return () => window.removeEventListener("sightguard:unauthorized", onUnauthorized);
  }, []);

  const applyTokenResponse = (res: TokenResponse): AuthUser => {
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  const login = async (username: string, password: string): Promise<AuthUser> => {
    const res = await api.loginUser({ username, password });
    return applyTokenResponse(res);
  };

  const register = async (payload: {
    username: string;
    display_name: string;
    password: string;
    role?: UserRole;
  }): Promise<AuthUser> => {
    const res = await api.registerUser(payload);
    return applyTokenResponse(res);
  };

  const logout = async (): Promise<void> => {
    try {
      if (getStoredToken()) {
        await api.logoutUser();
      }
    } catch {
      // Clear local session even if token already expired
    } finally {
      clearStoredToken();
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}

export function useOptionalAuth(): AuthContextValue | null {
  return useContext(AuthContext);
}
