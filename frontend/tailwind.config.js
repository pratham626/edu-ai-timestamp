/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        navy: {
          950: "#071324",
          900: "#0F2942",
          800: "#163A5C",
          700: "#1E4B75",
        },
      },
    },
  },
  plugins: [],
};
