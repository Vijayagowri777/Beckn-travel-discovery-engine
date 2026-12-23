import Navbar from "@/components/Navbar";
import Footer from "@/components/Footer";
import KpiClient from "./KpiClient";

export default function KpiPage() {
  return (
    <>
      <Navbar />
      <main style={{ flex: 1, backgroundColor: "var(--cream)" }}>
        <KpiClient />
      </main>
      <Footer />
    </>
  );
}
