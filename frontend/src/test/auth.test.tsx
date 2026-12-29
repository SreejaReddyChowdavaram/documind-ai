import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, expect, test } from "vitest";
import * as data from "./data";
import { open } from "./render";
import { failure, guest, server } from "./server";

const address = () => screen.getByTestId("address").textContent;
beforeEach(() => server.use(guest));

test("a visitor is sent to log in, then back to the page they wanted", async () => {
  let body: unknown;
  server.use(
    http.post("/api/auth/login", async ({ request }) => {
      body = await request.json();
      return HttpResponse.json(data.session);
    }),
  );
  const { user } = open("/collections");
  await user.type(await screen.findByLabelText("Email"), "asha@example.com");
  await user.type(screen.getByLabelText("Password"), "violet-harbour");
  await user.click(screen.getByRole("button", { name: "Log in" }));
  await waitFor(() => expect(address()).toBe("/collections"));
  expect(body).toEqual({ email: "asha@example.com", password: "violet-harbour" });
});

test("a wrong password shows the server's reason and keeps the email", async () => {
  server.use(http.post("/api/auth/login", () => failure(401, "invalid_credentials", "Email or password is incorrect.")));
  const { user } = open("/login");
  await user.type(await screen.findByLabelText("Email"), "asha@example.com");
  await user.type(screen.getByLabelText("Password"), "wrong");
  await user.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is incorrect.");
  expect(screen.getByLabelText("Email")).toHaveValue("asha@example.com");
});

test("registration checks the fields before calling the server", async () => {
  const { user } = open("/register");
  await user.type(await screen.findByLabelText("Email"), "not-an-email");
  await user.type(screen.getByLabelText("Password"), "short");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  expect(await screen.findByText("Enter your name.")).toBeVisible();
  expect(screen.getByText(/Enter an email address/)).toBeVisible();
  expect(screen.getByText("Use at least 10 characters.")).toBeVisible();
  expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
});

test("registering opens the dashboard", async () => {
  server.use(http.post("/api/auth/register", () => HttpResponse.json(data.session, { status: 201 })));
  const { user } = open("/register");
  await user.type(await screen.findByLabelText("Name"), "Asha Rao");
  await user.type(screen.getByLabelText("Email"), "asha@example.com");
  await user.type(screen.getByLabelText("Password"), "violet-harbour");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  expect(await screen.findByRole("heading", { name: "Hello, Asha" })).toBeVisible();
});
