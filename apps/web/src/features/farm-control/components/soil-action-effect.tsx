import styles from "./soil-action-effect.module.css";

const particles = [
  { left: "12%", animationDelay: "40ms" },
  { left: "25%", animationDelay: "140ms" },
  { left: "39%", animationDelay: "15ms" },
  { left: "52%", animationDelay: "105ms" },
  { left: "68%", animationDelay: "55ms" },
  { left: "81%", animationDelay: "175ms" },
  { left: "91%", animationDelay: "95ms" },
];

export function SoilActionEffect({ kind }: { kind: "water" | "fertilizer" }) {
  return (
    <div className={styles.effect} data-soil-effect={kind} aria-hidden="true">
      {particles.map((particle) => (
        <span
          className={styles.particle}
          key={particle.left}
          style={particle}
        />
      ))}
      {kind === "water" && (
        <>
          <span className={styles.ripple} />
          <span className={styles.ripple} />
        </>
      )}
    </div>
  );
}
