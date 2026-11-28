import LoginForm from "./LoginForm";

export const metadata = { title: "Sign in" };

export default async function Login({ searchParams }) {
  const { next = "/" } = await searchParams;
  return (
    <main className="auth">
      <header className="masthead small">
        <h1>Sign in</h1>
        <p className="lede">Faceless Production House review and operations.</p>
      </header>
      <LoginForm next={next} />
    </main>
  );
}
