import type { Metadata } from "next";
import { Archivo } from "next/font/google";
import "./globals.css";

const archivo = Archivo({ subsets: ["latin", "latin-ext"], variable: "--font-archivo", axes: ["wdth"] });

export const metadata: Metadata = { title: "QuantVolt", description: "Local quantitative trading terminal for NSE equities" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en" className={archivo.variable}><body>{children}</body></html>;
}
