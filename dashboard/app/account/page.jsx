import { currentUser } from "../../lib/session";
import PasswordForm from "./PasswordForm";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your account" };

export default async function Account({ searchParams }) {
  const { first } = await searchParams;
  const user = await currentUser();
  return (
    <main className="auth">
      <header className="masthead small">
        <h1>Your account</h1>
        <p className="lede">{user ? `Signed in as ${user.username} (${user.role === "admin" ? "admin" : "reviewer"}).` : ""}</p>
      </header>
      {first && <p className="panel waiting-note">Choose your own password before continuing. The one you received was temporary.</p>}
      <PasswordForm />
    </main>
  );
}
