import { Link } from "react-router";
import { useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  useTitle("Page not found");
  return (
    <div className="mx-auto max-w-lg px-6 py-24 text-center">
      <h1 className="text-3xl font-semibold">There's no page here</h1>
      <p className="mt-2 text-muted">The address may be mistyped, or the page was moved.</p>
      <Button asChild className="mt-6">
        <Link to="/">Go to the start</Link>
      </Button>
    </div>
  );
}
