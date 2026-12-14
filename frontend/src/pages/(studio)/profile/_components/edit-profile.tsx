import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Card } from "@/components/analytics/parts";
import { FormField } from "@/components/content-editor/form-field";
import { Button } from "@/components/ui/button";
import { Form } from "@/components/ui/form";
import { PageBody } from "@/components/ui/page-header";
import { useDiscover } from "@/hooks/use-discover";
import { type Profile, useUpdateProfile } from "@/hooks/use-profile";
import { useShowRecent } from "@/hooks/use-recent-items";
import { applyFieldErrors, getFieldMessage } from "@/lib/server-errors";
import { cn, getErrorMessage } from "@/lib/utils";

import { ConfirmPasswordDialog } from "./confirm-password-dialog";
import { PreferencesCard } from "./preferences-card";
import { ProfileCard, ProfileHeader } from "./profile-header";

/**
 * The edit tab: the site's profile fields, saved from the header, and
 * the password, changed in a dialog so password managers leave the
 * page's fields alone.
 */
export function EditProfile({ profile }: { profile?: Profile }) {
  const { t } = useTranslation();
  const showRecent = useShowRecent();
  const { data: discover } = useDiscover();
  const { mutateAsync: save, isPending } = useUpdateProfile();
  const form = useForm<Record<string, unknown>>({
    defaultValues: profile?.values ?? {},
  });
  const userModelLabel = discover?.user_model?.toLowerCase();
  const model = discover?.models.find((m) => m.label === userModelLabel);
  const fields = profile?.fields ?? [];
  const editable = fields.filter((field) => !field.readonly);
  // Values waiting for the current password: the server asks for it
  // when the email address changes.
  const [pending, setPending] = useState<Record<string, unknown> | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  // The saved values are the form's baseline. A refetch (such as on
  // returning to the tab) keeps what the editor is typing.
  useEffect(() => {
    if (profile) {
      form.reset(profile.values, { keepDirtyValues: true });
    }
  }, [profile, form]);

  async function submit(
    changed: Record<string, unknown>,
    currentPassword?: string,
  ) {
    try {
      const saved = await save(
        currentPassword === undefined
          ? changed
          : { ...changed, current_password: currentPassword },
      );
      form.reset(saved.values);
      setPending(null);
      toast.success(t("profile.saved"));
    } catch (e: unknown) {
      const passwordMessage = getFieldMessage(e, "current_password");

      if (passwordMessage) {
        // Asked for the first time: no error yet, just the dialog.
        setPasswordError(
          currentPassword === undefined ? null : passwordMessage,
        );
        setPending(changed);
        return;
      }

      setPending(null);

      if (!applyFieldErrors(e, form.setError as never)) {
        toast.error(getErrorMessage(e));
      }
    }
  }

  function onSubmit(values: Record<string, unknown>) {
    return submit(
      Object.fromEntries(
        editable.map((field) => [field.name, values[field.name]]),
      ),
    );
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col">
      <ProfileHeader
        current="/profile/edit"
        actions={
          editable.length > 0 && (
            <Button
              className="min-w-20"
              disabled={!profile || !form.formState.isDirty}
              isLoading={isPending}
              onClick={() => form.handleSubmit(onSubmit)()}
            >
              {t("common.save")}
            </Button>
          )
        }
      />
      <PageBody className="space-y-5">
        <ProfileCard user={profile?.user} />
        {profile && (
          <div className="grid gap-5 lg:grid-cols-2 items-start">
            {fields.length > 0 && model && (
              <Card title={t("profile.details")}>
                <Form {...form}>
                  <form
                    className="border-t p-4 grid gap-4 sm:grid-cols-2"
                    onSubmit={form.handleSubmit(onSubmit)}
                  >
                    {fields.map((field) => (
                      <div
                        key={field.name}
                        className={cn(field.col_span > 1 && "sm:col-span-2")}
                      >
                        <FormField formField={field} model={model} />
                      </div>
                    ))}
                    {/* Enter in a field saves, like the header's button. */}
                    <button type="submit" hidden />
                  </form>
                </Form>
              </Card>
            )}
            {/* With the preferences app, or recent pages to hide. */}
            {(profile.preferences || showRecent.available) && (
              <PreferencesCard preferences={profile.preferences ?? null} />
            )}
          </div>
        )}
      </PageBody>
      <ConfirmPasswordDialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) {
            setPending(null);
            setPasswordError(null);
          }
        }}
        description={t("profile.confirm_password.email_description")}
        isPending={isPending}
        error={passwordError}
        onSubmit={(password) => pending && submit(pending, password)}
      />
    </div>
  );
}
