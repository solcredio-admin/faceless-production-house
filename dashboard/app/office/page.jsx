import { redirect } from "next/navigation";

// The worker house is now the landing page.
export default function OfficePage() {
  redirect("/");
}
