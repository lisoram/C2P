"use client";

/**
 * The landing page is for visitors. It shows at once; if the API then says someone is logged
 * in, they go on to Projects. With no answer from the API the page stays.
 */

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { getMe } from "@/lib/api/auth";
import { HOME } from "@/lib/returnAddress";

export default function RedirectIfLoggedIn() {
  const router = useRouter();

  useEffect(() => {
    let live = true; // a visitor may already have left for Log in or Sign up
    getMe()
      .then((user) => live && user && router.replace(HOME))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [router]);

  return null;
}
