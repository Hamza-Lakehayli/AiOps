# Schémas Mermaid du rapport PFA

Les fichiers `.mmd` sont les sources éditables. Les `.png` correspondants sont les rendus utilisés dans le rapport Markdown et dans Word. Le Gantt utilise une date d’ancrage technique pour afficher des semaines relatives ; il ne contient pas de dates réelles de réalisation.

La figure 10 (`prevention-loop.mmd`) distingue la décision d’observation V6 de la branche utilisée uniquement dans les tests scénarisés.

Après modification d’un schéma, régénérer son rendu depuis PowerShell à la racine du projet :

```powershell
$directory = 'docs/diagrams/mermaid'
Get-ChildItem $directory -Filter '*.mmd' | ForEach-Object {
    $image = [IO.Path]::ChangeExtension($_.FullName, '.png')
    npx --yes @mermaid-js/mermaid-cli@12.2.0 -c "$directory/report-theme.json" -i $_.FullName -o $image --size 1050 -s 3 -b white
    if ($LASTEXITCODE) { throw "Échec du rendu : $($_.Name)" }
}
```
