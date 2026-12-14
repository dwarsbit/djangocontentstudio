import { PageBody } from "@/components/ui/page-header";
import type { Profile } from "@/hooks/use-profile";
import { cn } from "@/lib/utils";

import { PasswordCard } from "./password-card";
import { ProfileCard, ProfileHeader } from "./profile-header";
import { SessionsCard } from "./sessions-card";
import { TwoFactorCard } from "./two-factor-card";

/**
 * The Security tab: where the user is logged in (with the sessions
 * app) next to their password and two-factor login.
 */
export function SecurityTab({ profile }: { profile?: Profile }) {
  const side = profile && (profile.password || profile.two_factor);

  return (
    <div className="flex-1 min-h-0 flex flex-col">
      <ProfileHeader current="/profile/security" />
      <PageBody className="space-y-5">
        <ProfileCard user={profile?.user} />
        {profile && (
          <div
            className={cn(
              "grid gap-5 items-start",
              profile.sessions && side
                ? "lg:grid-cols-[3fr_2fr]"
                : "lg:grid-cols-2",
            )}
          >
            {profile.sessions && <SessionsCard />}
            {side && (
              <div
                className={cn(
                  "grid gap-5",
                  !profile.sessions && "lg:col-span-2 lg:grid-cols-2",
                )}
              >
                {profile.password && <PasswordCard />}
                {profile.two_factor && (
                  <TwoFactorCard
                    state={profile.two_factor}
                    passwordRequired={profile.password}
                  />
                )}
              </div>
            )}
          </div>
        )}
      </PageBody>
    </div>
  );
}
