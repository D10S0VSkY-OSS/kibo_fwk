import type { ReactNode } from "react";

export const metadata = {
  title: "Kibo AG-UI · CopilotKit",
  description: "CopilotKit frontend for a kibo_fwk AG-UI agent",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body style={{ margin: 0, fontFamily: "system-ui, sans-serif" }}>
        {children}
      </body>
    </html>
  );
}
