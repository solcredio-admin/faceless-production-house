import { currentUser } from "../../lib/session";
import { worker } from "../../lib/worker";
import Users from "./Users";

export const dynamic = "force-dynamic";
export const metadata = { title: "Users" };

export default async function UsersPage() {
  const me = await currentUser();
  const users = await worker("/users");
  return (
    <main>
      <header className="masthead small">
        <h1>Users</h1>
        <p className="lede">Admins see every tab on the tailnet address. Reviewers see only Review, here or at review.solcredio.net.</p>
      </header>
      <Users initial={users} me={me?.username} />
    </main>
  );
}
