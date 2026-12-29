import { zodResolver } from "@hookform/resolvers/zod";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api } from "@/api/client";
import { useAction } from "@/api/queries";
import type { Dashboard, Paged, User } from "@/api/types";
import { PageBody, useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows, PageHeader } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/form";
import { formatDate } from "@/lib/utils";
import { useSession } from "@/stores/session";
import { ActivityList } from "./dashboard";

const schema = z.object({ name: z.string().trim().min(1, "Enter your name.").max(120, "Use at most 120 characters.") });
const PAGE = 20;

export default function Profile() {
  useTitle("Profile");
  const user = useSession((state) => state.user)!;
  const form = useForm({ resolver: zodResolver(schema), values: { name: user.name } });
  const save = useAction((json: { name: string }) => api<User>("/users/me", { method: "PATCH", json }), {
    done: "Name saved",
    onSuccess: useSession.getState().setUser,
  });
  const activity = useInfiniteQuery({
    queryKey: ["activity"],
    queryFn: ({ pageParam }) =>
      api<Paged<Dashboard["recent_activity"][number]>>("/analytics/activity", { params: { limit: PAGE, offset: pageParam } }),
    initialPageParam: 0,
    getNextPageParam: (last) => (last.offset + last.limit < last.total ? last.offset + last.limit : undefined),
  });
  const items = activity.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <PageBody className="max-w-3xl">
      <PageHeader title="Profile">
        {user.email}. Member since {formatDate(user.created_at)}.
      </PageHeader>
      <form className="flex flex-wrap items-start gap-3" onSubmit={(event) => void form.handleSubmit((values) => save.mutate(values))(event)}>
        <Field label="Name" error={form.formState.errors.name?.message} className="w-full max-w-sm">
          <Input autoComplete="name" {...form.register("name")} />
        </Field>
        <Button type="submit" className="mt-6.5" busy={save.isPending} disabled={!form.formState.isDirty}>
          Save name
        </Button>
      </form>
      <section className="mt-12">
        <h2 className="border-b pb-3 text-xl font-semibold">Everything you've done</h2>
        {activity.isError ? (
          <ErrorState error={activity.error} onRetry={() => void activity.refetch()} />
        ) : activity.isPending ? (
          <LoadingRows className="mt-3 h-10" />
        ) : items.length === 0 ? (
          <p className="mt-4 text-muted">Your uploads, questions and study material will be listed here.</p>
        ) : (
          <ActivityList items={items} />
        )}
        {activity.hasNextPage && (
          <Button look="outline" className="mt-5" busy={activity.isFetchingNextPage} onClick={() => void activity.fetchNextPage()}>
            Show older activity
          </Button>
        )}
      </section>
    </PageBody>
  );
}
