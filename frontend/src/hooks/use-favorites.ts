import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { useDiscover } from "@/hooks/use-discover";
import { useHttp } from "@/hooks/use-http";
import { useMe } from "@/hooks/use-me";
import { applyMove, type Move } from "@/lib/reorder";
import { useStoredList } from "@/lib/stored-list";
import { useTenant } from "@/tenant";

export interface Favorite {
  id: string;
  model: string;
  // The object's id; null for the model itself.
  object_id: string | null;
  title: string;
}

const same = (favorite: Favorite, model: string, objectId: string | null) =>
  favorite.model === model &&
  (favorite.object_id ?? null) === (objectId ?? null);

/** The path a favorite opens. */
export function favoritePath(favorite: {
  model: string;
  object_id: string | null;
}) {
  return favorite.object_id === null
    ? `/content/${favorite.model}`
    : `/content/${favorite.model}/${encodeURIComponent(favorite.object_id)}`;
}

/**
 * The editor's favorites (MAIN_MENU_FAVORITES): on the server with the
 * preferences app, in this browser without it. Models the editor no
 * longer sees are left out either way.
 */
export function useFavorites() {
  const { t } = useTranslation();
  const http = useHttp();
  const queryClient = useQueryClient();
  const { data: discover } = useDiscover();
  const { data: me } = useMe();
  const { tenantId } = useTenant();
  const enabled = !!discover?.favorites?.enabled;
  const stored = enabled && !!discover?.favorites?.stored;
  const queryKey = ["favorites", tenantId ?? ""];

  const { data: serverFavorites = [] } = useQuery({
    enabled: stored,
    retry: false,
    queryKey,
    async queryFn() {
      const { data } = await http.get<Favorite[]>("/favorites");

      return data.map((favorite) => ({ ...favorite, id: String(favorite.id) }));
    },
  });

  const [localFavorites, updateLocal] = useStoredList<Favorite>(
    enabled && !stored && me ? `favorites:${me.id}:${tenantId ?? ""}` : null,
  );

  const setServer = (favorites: Favorite[]) =>
    queryClient.setQueryData(queryKey, favorites);
  const failed = () => {
    toast.error(t("favorites.failed"));
    queryClient.invalidateQueries({ queryKey: ["favorites"] });
  };

  const { mutate: add } = useMutation({
    async mutationFn(input: { model: string; objectId: string | null }) {
      const { data } = await http.post<Favorite>("/favorites", {
        model: input.model,
        object_id: input.objectId,
      });

      return data;
    },
    onSuccess(favorite) {
      const current =
        queryClient.getQueryData<Favorite[]>(queryKey) ?? serverFavorites;
      const added = { ...favorite, id: String(favorite.id) };

      setServer([...current.filter((other) => other.id !== added.id), added]);
    },
    onError: failed,
  });

  const { mutate: removeOnServer } = useMutation({
    async mutationFn(id: string) {
      await http.delete(`/favorites/${id}`);
    },
    onMutate(id) {
      setServer(serverFavorites.filter((favorite) => favorite.id !== id));
    },
    onError: failed,
  });

  const { mutate: orderOnServer } = useMutation({
    async mutationFn(ordered: Favorite[]) {
      await http.post("/favorites/order", {
        ids: ordered.map((favorite) => Number(favorite.id)),
      });
    },
    onMutate(ordered) {
      setServer(ordered);
    },
    onError: failed,
  });

  const known = new Set((discover?.models ?? []).map((model) => model.label));
  const favorites = (stored ? serverFavorites : localFavorites).filter(
    (favorite) => known.has(favorite.model),
  );

  const find = (model: string, objectId: string | null) =>
    favorites.find((favorite) => same(favorite, model, objectId));

  const remove = (id: string) => {
    if (stored) {
      removeOnServer(id);
    } else {
      updateLocal((items) => items.filter((favorite) => favorite.id !== id));
    }
  };

  return {
    enabled,
    favorites,
    isFavorite: (model: string, objectId: string | null) =>
      !!find(model, objectId),
    toggle(model: string, objectId: string | null, title: string) {
      const existing = find(model, objectId);

      if (existing) {
        remove(existing.id);
      } else if (stored) {
        add({ model, objectId });
      } else {
        updateLocal((items) => [
          ...items.filter((favorite) => !same(favorite, model, objectId)),
          {
            id: `${model}:${objectId ?? ""}`,
            model,
            object_id: objectId,
            title,
          },
        ]);
      }
    },
    remove,
    move(id: string, move: Move) {
      const ordered = applyMove(favorites, id, move);

      if (stored) {
        orderOnServer(ordered);
      } else {
        updateLocal(() => ordered);
      }
    },
    // A favorite's title kept in the browser follows the object's.
    rename(model: string, objectId: string | null, title: string) {
      if (
        !stored &&
        find(model, objectId) &&
        find(model, objectId)!.title !== title
      ) {
        updateLocal((items) =>
          items.map((favorite) =>
            same(favorite, model, objectId) ? { ...favorite, title } : favorite,
          ),
        );
      }
    },
  };
}
