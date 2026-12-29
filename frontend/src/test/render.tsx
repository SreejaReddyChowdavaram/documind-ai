import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { Toaster } from "sonner";
import { refreshSession } from "@/api/client";
import { queryClient } from "@/api/queries";
import { AppRoutes } from "@/App";

const Address = () => <output data-testid="address">{useLocation().pathname}</output>;

/** The whole application at an address, with only the network replaced. */
export function open(path: string) {
  void refreshSession();
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
        <Address />
      </MemoryRouter>
      <Toaster />
    </QueryClientProvider>,
  );
  return { ...view, user: userEvent.setup() };
}
