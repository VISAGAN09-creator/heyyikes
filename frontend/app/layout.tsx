import "./globals.css";
import type { ReactNode } from "react";

export const metadata = {
  title: "Heyyikes · Personal Financial Intelligence",
  description: "Synthetic-mode financial decision intelligence workspace",
};

export default function Layout({children}: {children: ReactNode}) {
  return (
    <html lang="en">
      <body>
        <header>
          <div>
            <strong>Heyyikes</strong>
            <span className="pill ml-3">Synthetic local mode</span>
          </div>
          <nav aria-label="Workspace">
            <a href="#overview">Overview</a>
            <a href="#evidence">Evidence</a>
          </nav>
        </header>
        {children}
      </body>
    </html>
  );
}
