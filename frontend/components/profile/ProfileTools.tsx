"use client";

/**
 * Profile's "Tool collection": Shop setup's data and cards (useShop, ToolCollection), so a
 * change in either place shows in both. It needs no drawing and no part model. An empty shop
 * shows the design's empty state until the catalogue is opened.
 */

import ToolCollection, { ShopToolDetail } from "@/components/shop/ToolCollection";
import { useShop } from "@/components/shop/useShop";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";

export default function ProfileTools() {
  const data = useShop();
  const { loading, error, tools, machines, addingTools, setAddingTools } = data;
  const empty = !loading && !error && !tools.length && !machines.length && !addingTools;

  return (
    <>
      <div className="space-y-1.5">
        <h2 className={ui.title}>Tool collection</h2>
        <p className={ui.subtitle}>The same list as Shop setup. A change in either place shows in both.</p>
      </div>
      {error && <Callout tone="error">{error}</Callout>}
      {loading && !error && <p className="text-sm text-muted">Loading…</p>}
      {empty && (
        <section className={`${ui.card} flex flex-col items-center gap-3.5 px-8 py-[72px] text-center`}>
          <span className="flex size-14 items-center justify-center rounded-xl bg-canvas">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/rocetri/step-shop-setup.svg" width={24} height={24} alt="" />
          </span>
          <h3 className="font-display text-[22px] font-bold text-ink">No tools or machines yet</h3>
          <p className="text-sm text-muted">Add the ones your shop owns. Process plans are made around this list.</p>
          <button type="button" className={ui.primary} onClick={() => setAddingTools(true)}>
            Add from the catalogue
          </button>
        </section>
      )}
      {!loading && !empty && <ToolCollection data={data} />}
      <ShopToolDetail data={data} />
    </>
  );
}
