export type Language = 'zh' | 'en' | 'th';
export type Theme = 'light' | 'dark';
export type Localized = Record<string, string>;
export type AppDef = { id: string; module: string; route: string; group: string; icon: string; name: Localized; description: Localized };
export type Me = {
  user: { id: number; login: string; name: string; language: string; theme: string; roles: string[]; department_id?: number | null; must_change_password: boolean };
  permissions: string[];
  scopes: Record<string, string>;
  apps: AppDef[];
  modules: { id: string; version: string; name: Localized }[];
  settings: Record<string, string | number | boolean | null>;
};
export type RecordData = Record<string, any>;
export type PageData<T = RecordData> = { items: T[]; total?: number };
