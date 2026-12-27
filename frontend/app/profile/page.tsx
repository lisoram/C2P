"use client";

/**
 * Profile (Figma "Profile", 5:817): your details and your tool collection, opened from the
 * header's Profile button. Log out is in the title row and depends on nothing else here:
 * each section below shows its own errors, and a broken one does not take the page down.
 */

import LogOutButton from "@/components/auth/LogOutButton";
import PersonalDetails from "@/components/profile/PersonalDetails";
import ProfileTools from "@/components/profile/ProfileTools";
import { ui } from "@/components/ui/design";
import SectionBoundary from "@/components/ui/SectionBoundary";

export default function ProfilePage() {
  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1 space-y-1.5">
            <h1 className={ui.title}>Profile</h1>
            <p className={ui.subtitle}>Your details and your tool collection.</p>
          </div>
          <LogOutButton />
        </div>

        <SectionBoundary what="your details">
          <PersonalDetails />
        </SectionBoundary>
        <SectionBoundary what="your tool collection">
          <ProfileTools />
        </SectionBoundary>
      </main>
    </div>
  );
}
