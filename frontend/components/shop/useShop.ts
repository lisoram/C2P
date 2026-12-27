"use client";

/**
 * The user's shop as Shop setup and Profile show it: one set of API calls, so the two pages
 * cannot hold different copies. Read again after every change here, and when the user comes
 * back to the tab (it may have been changed in another one). Boxes being typed in keep their
 * text (QtyInput and the forms hold their own).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { stepsChanged } from "@/components/shell/stepRules";

import {
  describeError,
  getAllOwnedTools,
  getCatalogueMachines,
  getDefaultShop,
  getOwnedMachines,
  getStarterKits,
  getSummary,
  getWarnings,
  setToolOwned,
  type CatalogueMachine,
  type OwnedMachine,
  type OwnedTool,
  type Shop,
  type ShopSummary,
  type ShopWarning,
  type StarterKit,
} from "@/lib/api/shop";

export function useShop() {
  const [shop, setShop] = useState<Shop | null>(null);
  const [summary, setSummary] = useState<ShopSummary | null>(null);
  const [warnings, setWarnings] = useState<ShopWarning[]>([]);
  const [tools, setTools] = useState<OwnedTool[]>([]);
  const [machines, setMachines] = useState<OwnedMachine[]>([]);
  const [kits, setKits] = useState<StarterKit[]>([]);
  const [catalogueMachines, setCatalogueMachines] = useState<CatalogueMachine[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);
  const [openTool, setOpenTool] = useState<string | null>(null);
  const [addingTools, setAddingTools] = useState(false);
  const newest = useRef(0); // an older answer that arrives late is dropped

  useEffect(() => {
    getDefaultShop().then(setShop).catch((e) => setError(describeError(e)));
    getStarterKits().then(setKits).catch(() => setKits([]));
  }, []);

  const load = useCallback(async () => {
    if (!shop) return;
    const mine = ++newest.current;
    try {
      const [s, w, t, m, cm] = await Promise.all([
        getSummary(shop.shop_code),
        getWarnings(shop.shop_code),
        getAllOwnedTools(shop.shop_code),
        getOwnedMachines(shop.shop_code),
        getCatalogueMachines(),
      ]);
      if (mine !== newest.current) return;
      setSummary(s);
      setWarnings(w);
      setTools(t);
      setMachines(m);
      setCatalogueMachines(cm);
      setError(null);
    } catch (e) {
      if (mine === newest.current) setError(describeError(e));
    } finally {
      if (mine === newest.current) setLoading(false);
    }
  }, [shop]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const changed = useCallback(() => {
    setRefreshKey((k) => k + 1);
    stepsChanged(); // tools and machines open or lock Process plan
  }, []);

  useEffect(() => {
    const back = () => {
      if (document.visibilityState === "visible") changed();
    };
    window.addEventListener("focus", back);
    document.addEventListener("visibilitychange", back);
    return () => {
      window.removeEventListener("focus", back);
      document.removeEventListener("visibilitychange", back);
    };
  }, [changed]);

  const ownedQty = (code: string) => tools.find((t) => t.tool_code === code)?.qty_owned ?? 0;

  async function addTool(code: string, addQty: number, ownedNow: number) {
    if (!shop) return;
    await setToolOwned(shop.shop_code, code, ownedNow + addQty);
    changed();
  }

  return {
    shop, summary, warnings, tools, machines, kits, catalogueMachines, error, loading,
    refreshKey, changed, ownedQty, addTool, openTool, setOpenTool, addingTools, setAddingTools,
  };
}

export type ShopData = ReturnType<typeof useShop>;
