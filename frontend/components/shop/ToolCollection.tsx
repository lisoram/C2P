"use client";

/**
 * What the shop owns: the starter kit button, the Tools card with the catalogue, and the
 * Machines card. Shop setup's first step and Profile's "Tool collection" are both this
 * component on the same data (useShop). ShopToolDetail is the panel a tool's name opens;
 * the page places it, as Shop setup also opens it from the warnings box.
 */

import CatalogueBrowser from "@/components/shop/CatalogueBrowser";
import { OwnedMachines, OwnedTools, StarterKitButton } from "@/components/shop/OwnedList";
import ToolDetailPanel from "@/components/shop/ToolDetailPanel";
import type { ShopData } from "@/components/shop/useShop";
import { ui } from "@/components/ui/design";

export default function ToolCollection({ data }: { data: ShopData }) {
  const {
    shop, tools, machines, kits, catalogueMachines, refreshKey, changed, addTool,
    setOpenTool, addingTools, setAddingTools,
  } = data;
  if (!shop) return null;
  return (
    <div className="space-y-5 animate-fade-in">
      <StarterKitButton kits={kits} shopCode={shop.shop_code} onChanged={changed} />

      <section className={`${ui.card} overflow-hidden`}>
        <div className={ui.cardHead}>
          <h2 className={ui.cardTitle}>
            Tools <span className="text-[13px] font-normal text-muted">({tools.length} kinds)</span>
          </h2>
          <button
            onClick={() => setAddingTools(!addingTools)}
            aria-expanded={addingTools}
            className="rounded text-[13px] font-semibold text-ink transition-colors duration-200 ease-out hover:text-accent-light focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light"
          >
            {addingTools ? "Close catalogue" : "+ Add tools from the catalogue"}
          </button>
        </div>
        {addingTools && (
          <div className="border-b border-line bg-canvas/60 p-4 animate-fade-in">
            <CatalogueBrowser
              shopCode={shop.shop_code}
              refreshKey={refreshKey}
              onAdd={addTool}
              onOpenTool={setOpenTool}
            />
          </div>
        )}
        <OwnedTools
          tools={tools}
          shopCode={shop.shop_code}
          onChanged={changed}
          onOpenTool={setOpenTool}
        />
      </section>

      <section className={`${ui.card} overflow-hidden`}>
        <div className={ui.cardHead}>
          <h2 className={ui.cardTitle}>Machines</h2>
        </div>
        <OwnedMachines
          machines={machines}
          catalogue={catalogueMachines}
          shopCode={shop.shop_code}
          onChanged={changed}
        />
      </section>
    </div>
  );
}

export function ShopToolDetail({ data }: { data: ShopData }) {
  const { openTool, setOpenTool, ownedQty, addTool } = data;
  if (!openTool) return null;
  return (
    <ToolDetailPanel
      toolCode={openTool}
      ownedQty={ownedQty}
      onAdd={(code) => addTool(code, 1, ownedQty(code))}
      onClose={() => setOpenTool(null)}
    />
  );
}
