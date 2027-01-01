import { create } from "zustand";

export interface MenuItem {
  menu_code: string;
  label: string;
  route: string | null;
  parent_code: string | null;
  enabled: boolean;
}
export interface Me {
  user_id: number;
  ads_id: string;
  full_name: string | null;
  roles: string[];
  permissions: string[];
  menus: MenuItem[];
}

interface AuthState {
  token: string | null;
  me: Me | null;
  setToken: (token: string) => void;
  setMe: (me: Me) => void;
  clear: () => void;
}

// The access token lives in memory only; the refresh cookie is HttpOnly.
export const useAuth = create<AuthState>((set) => ({
  token: null,
  me: null,
  setToken: (token) => set({ token }),
  setMe: (me) => set({ me }),
  clear: () => set({ token: null, me: null }),
}));
