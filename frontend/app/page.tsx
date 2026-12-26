import { redirect } from "next/navigation";

import { HOME } from "@/lib/returnAddress";

/** Until the landing page is built: on to Projects, which sends a visitor to Log in. */
export default function Root() {
  redirect(HOME);
}
