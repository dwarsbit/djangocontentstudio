import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Card } from "@/components/analytics/parts";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useChangePassword } from "@/hooks/use-profile";
import { getFieldErrors } from "@/lib/server-errors";
import { getErrorMessage } from "@/lib/utils";

/**
 * The password on the Security tab, changed in a dialog so password
 * managers leave the page's fields alone.
 */
export function PasswordCard() {
  const { t } = useTranslation();

  return (
    <Card title={t("profile.password.title")}>
      <div className="border-t p-4 flex flex-wrap items-center gap-4">
        <p className="flex-1 min-w-48 text-sm text-muted-foreground">
          {t("profile.password.description")}
        </p>
        <PasswordDialog />
      </div>
    </Card>
  );
}

const EMPTY = { current_password: "", new_password: "", confirm: "" };

type PasswordErrors = Partial<Record<keyof typeof EMPTY, string>>;

/** The password change: current password, then the new one twice. */
function PasswordDialog() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState(EMPTY);
  const [errors, setErrors] = useState<PasswordErrors>({});
  const { mutateAsync: change, isPending } = useChangePassword();

  function update(name: keyof typeof EMPTY, value: string) {
    setValues((current) => ({ ...current, [name]: value }));
    setErrors((current) => ({ ...current, [name]: undefined }));
  }

  async function submit() {
    if (values.new_password !== values.confirm) {
      setErrors({ confirm: t("profile.password.mismatch") });
      return;
    }

    try {
      await change({
        current_password: values.current_password,
        new_password: values.new_password,
      });
      toast.success(t("profile.password.changed"));
      setOpen(false);
    } catch (e: unknown) {
      const fieldErrors = getFieldErrors(e);

      if (!fieldErrors) {
        toast.error(getErrorMessage(e));
        return;
      }

      setErrors(
        Object.fromEntries(
          Object.entries(fieldErrors).map(([key, messages]) => [
            key,
            Array.isArray(messages) ? messages.join(" ") : String(messages),
          ]),
        ),
      );
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        // Nothing typed is kept for the next time.
        setValues(EMPTY);
        setErrors({});
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline">{t("profile.password.change")}</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{t("profile.password.change")}</DialogTitle>
          <DialogDescription>
            {t("profile.password.dialog_description")}
          </DialogDescription>
        </DialogHeader>
        <form
          id="change-password"
          className="grid gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          <PasswordInput
            name="current_password"
            label={t("profile.password.current")}
            autoComplete="current-password"
            value={values.current_password}
            error={errors.current_password}
            onChange={update}
          />
          <PasswordInput
            name="new_password"
            label={t("profile.password.new")}
            autoComplete="new-password"
            value={values.new_password}
            error={errors.new_password}
            onChange={update}
          />
          <PasswordInput
            name="confirm"
            label={t("profile.password.confirm")}
            autoComplete="new-password"
            value={values.confirm}
            error={errors.confirm}
            onChange={update}
          />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            {t("common.cancel")}
          </Button>
          <Button
            type="submit"
            form="change-password"
            isLoading={isPending}
            disabled={
              !values.current_password ||
              !values.new_password ||
              !values.confirm
            }
          >
            {t("profile.password.change")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function PasswordInput({
  name,
  label,
  autoComplete,
  value,
  error,
  onChange,
}: {
  name: keyof typeof EMPTY;
  label: string;
  autoComplete: string;
  value: string;
  error?: string;
  onChange(name: keyof typeof EMPTY, value: string): void;
}) {
  const id = `password-${name}`;

  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        name={name}
        type="password"
        autoComplete={autoComplete}
        value={value}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(event) => onChange(name, event.target.value)}
      />
      {error && (
        <p id={`${id}-error`} className="text-destructive text-xs">
          {error}
        </p>
      )}
    </div>
  );
}
