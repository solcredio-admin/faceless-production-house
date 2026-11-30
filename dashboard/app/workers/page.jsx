import WorkerGuide from "./WorkerGuide";

export const metadata = { title: "Worker guide" };

export default function WorkersPage() {
  return (
    <main>
      <header className="masthead small">
        <h1>Worker guide</h1>
        <p className="lede">What each bot does, where work moves next, and what the crew is working on now.</p>
      </header>
      <WorkerGuide />
    </main>
  );
}
