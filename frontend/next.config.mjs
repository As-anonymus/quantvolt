const dev = process.env.NODE_ENV === "development";
/** @type {import('next').NextConfig} */
export default {
  ...(dev
    ? { rewrites: async () => [{ source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" }] }
    : { output: "export" }),
};
