// SignalLight.jsx → TRAFFIC SIGNAL CIRCLE

import tokens from "../styles/tokens";

function SignalLight({ signal }) {
  const color =
    signal === "GREEN"
      ? tokens.green
      : signal === "AMBER" || signal === "YELLOW"
        ? tokens.amber
        : tokens.red;

  return (
    <div style={{
      width: "60px",
      height: "60px",
      borderRadius: "50%",
      margin: "15px auto",

      backgroundColor: color,

      boxShadow: `0 0 20px ${color}`
    }} />
  );
}

export default SignalLight;