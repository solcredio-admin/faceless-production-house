// The contact address comes from the server's .env, so no personal address lives in the public repository.
export function Contact() {
  const email = process.env.CONTACT_EMAIL;
  const href = email ? `mailto:${email}` : "https://github.com/solcredio-admin/faceless-production-house/issues";
  return <p>Questions and deletion requests: <a href={href}>{email || "open an issue on the project page"}</a>.</p>;
}
