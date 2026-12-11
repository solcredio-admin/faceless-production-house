import { worker } from "../../lib/worker";
import Topics from "./Topics";

export const dynamic = "force-dynamic";
export const metadata = { title: "Topics" };

export default async function TopicsPage() {
  const data = await worker("/topic-queue");
  return (
    <main>
      <header className="masthead small">
        <h1>Topics</h1>
        <p className="lede">Approved topics are produced first. Rejected topics are never produced.</p>
      </header>
      <Topics required={data.required} topics={data.topics} />
    </main>
  );
}
