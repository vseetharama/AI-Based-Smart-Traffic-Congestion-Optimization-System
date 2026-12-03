import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { motion } from "framer-motion";
import { Menu, Route, X } from "lucide-react";

const links = [
  { to: "/", label: "Home" },
  { to: "/dashboard", label: "Dashboard" },
  { to: "/analytics", label: "Analytics" },
  { to: "/upload", label: "Upload" },
  { to: "/members", label: "Team" },
];

export default function Layout({ children, standalone = false }) {
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButtonRef = useRef(null);

  useEffect(() => {
    if (!menuOpen) return undefined;

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [menuOpen]);

  return (
    <div
      className="app-shell min-h-screen w-full max-w-full overflow-x-hidden"
      style={{
        background: "var(--bg-primary)",
        color: "var(--text-primary)",
      }}
    >
      <header className="app-header">
        <div className="app-brand">
          <Route className="h-5 w-5 text-[#173B2E] sm:h-6 sm:w-6" strokeWidth={2.2} />
          <h2 className="app-brand-title">
            <span className="hidden lg:inline">AI-Based Smart Traffic Congestion Optimization System</span>
            <span className="hidden md:inline lg:hidden">AI-Based Smart Traffic System</span>
            <span className="inline md:hidden">AI Traffic</span>
          </h2>
        </div>

        {!standalone && (
          <>
          <button
            ref={menuButtonRef}
            type="button"
            className="app-menu-toggle"
            aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={menuOpen}
            aria-controls="primary-navigation"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />}
          </button>
          <nav
            id="primary-navigation"
            className={`app-navigation${menuOpen ? " is-open" : ""}`}
            aria-label="Primary navigation"
          >
            {links.map((link) => {
              const isActive = location.pathname === link.to;
              return (
                <Link
                  key={link.to}
                  to={link.to}
                  className={`app-navigation-link${isActive ? " is-active" : ""}`}
                  aria-current={isActive ? "page" : undefined}
                  onClick={() => setMenuOpen(false)}
                >
                  <span>{link.label}</span>
                  <motion.span
                    className="absolute bottom-[-0.25rem] left-0 h-[2px] rounded-full"
                    style={{ background: "#27845A" }}
                    initial={false}
                    animate={{ width: isActive ? "100%" : "0%" }}
                    transition={{ duration: 0.25 }}
                  />
                </Link>
              );
            })}
          </nav>
          </>
        )}
      </header>

      <main className="app-main w-full max-w-full px-4 py-10 sm:px-6 lg:px-8 xl:px-10">
        {children}
      </main>
    </div>
  );
}