import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

// Usage: node generate_npm_notices.mjs <output_path>
const outputPath = process.argv[2];
if (!outputPath) {
  console.error("Usage: node generate_npm_notices.mjs <output_path>");
  process.exit(1);
}

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, '../..');
const desktopPath = path.join(repoRoot, 'desktop');

const lockPath = path.join(desktopPath, 'package-lock.json');
if (!fs.existsSync(lockPath)) {
  console.error(`Error: package-lock.json not found at ${lockPath}`);
  process.exit(1);
}

const lockData = JSON.parse(fs.readFileSync(lockPath, 'utf8'));
const packages = lockData.packages || {};

const runtimeKeys = Object.keys(packages).filter(key => {
  if (key === "") return false; // Exclude root package entry
  const entry = packages[key];
  return !entry.dev; // include packages not marked dev
});

const resolvedPackages = [];

for (const key of runtimeKeys) {
  const packageDir = path.join(desktopPath, key);
  if (!fs.existsSync(packageDir)) {
    console.error(`Error: Runtime package directory not found at ${packageDir}`);
    process.exit(1);
  }

  const pkgJsonPath = path.join(packageDir, 'package.json');
  if (!fs.existsSync(pkgJsonPath)) {
    console.error(`Error: package.json not found at ${pkgJsonPath}`);
    process.exit(1);
  }

  const pkgJson = JSON.parse(fs.readFileSync(pkgJsonPath, 'utf8'));
  const name = pkgJson.name;
  const version = pkgJson.version;

  if (!name) {
    console.error(`Error: Package name is missing in package.json at ${pkgJsonPath}`);
    process.exit(1);
  }
  if (!version) {
    console.error(`Error: Package version is missing in package.json at ${pkgJsonPath}`);
    process.exit(1);
  }

  // Licence expression check
  const license = pkgJson.license || pkgJson.licenses;
  if (!license) {
    console.error(`Error: Package ${name} has no licence metadata.`);
    process.exit(1);
  }

  const licenseExpression = typeof license === 'object'
    ? (Array.isArray(license) ? license.map(l => l.type || JSON.stringify(l)).join(', ') : license.type || JSON.stringify(license))
    : license;

  // Find licence files
  const files = fs.readdirSync(packageDir);
  const licenseFiles = files.filter(f => {
    const isFile = fs.statSync(path.join(packageDir, f)).isFile();
    if (!isFile) return false;
    return /^(license|licence|copying|notice)/i.test(f);
  });

  if (licenseFiles.length === 0) {
    console.error(`Error: No licence or notice text files found in package ${name} at ${packageDir}`);
    process.exit(1);
  }

  // Sort licenseFiles deterministically (case-insensitive with stable fallback)
  licenseFiles.sort((a, b) => {
    const aLower = a.toLowerCase();
    const bLower = b.toLowerCase();
    if (aLower < bLower) return -1;
    if (aLower > bLower) return 1;
    if (a < b) return -1;
    if (a > b) return 1;
    return 0;
  });

  // Read all found licence/notice files
  const texts = licenseFiles.map(f => {
    const filePath = path.join(packageDir, f);
    const content = fs.readFileSync(filePath, 'utf8');
    return {
      fileName: f,
      content: content.trim()
    };
  });

  resolvedPackages.push({
    name,
    version,
    licenseExpression,
    relativeSourcePath: key,
    texts
  });
}

resolvedPackages.sort((a, b) => {
  const nameCompare = a.name.localeCompare(b.name);
  if (nameCompare !== 0) return nameCompare;
  return a.version.localeCompare(b.version);
});

let outputText = '';
for (const pkg of resolvedPackages) {
  outputText += `========================================================================\n`;
  outputText += `Package: ${pkg.name} v${pkg.version}\n`;
  outputText += `License: ${pkg.licenseExpression}\n`;
  outputText += `Source: ${pkg.relativeSourcePath}\n`;
  outputText += `------------------------------------------------------------------------\n`;
  for (const file of pkg.texts) {
    outputText += `[File: ${file.fileName}]\n\n`;
    outputText += `${file.content}\n\n`;
  }
}

fs.writeFileSync(outputPath, outputText, 'utf8');
console.log(`Successfully generated npm third-party notices to ${outputPath}`);
