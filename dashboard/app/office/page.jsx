import Office from "./Office";

export const metadata = { title: "Worker office" };

export default function OfficePage() {
  return (
    <main>
      <header className="masthead small">
        <h1>Worker office</h1>
        <p className="lede">Every bot is a real worker. It sits at its desk while it has a job, naps in the sleeping quarters when idle, and goes to repair if it stops checking in.</p>
      </header>
      <Office />
    </main>
  );
}
