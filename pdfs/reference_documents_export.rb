# frozen_string_literal: true
#
# reference_documents_export.rb -- every ReferenceDocument (the PDF or link AntCat holds for a reference) with
# its id. READ ONLY: plucks, nothing is saved.
#
# Why (17 Dec 2026): run_pdf_detach.sh takes a manifest of reference_id, file_name, document_id, and no other
# export gives the document id. The 17 Dec check of the Mac library found 31 files carrying another reference's
# paper and 5 broken documents; to take them off, their document ids are needed. created_at also shows the
# documents editors added after the 7 Dec export (the top-up fetch).
#
# Run with run_readonly_export.sh; writes "$OUT_PREFIX"_reference_documents.tsv:
#   document_id, reference_id, file_file_name, url, created_at, updated_at (those the table has)

out = "#{ENV.fetch('OUT_PREFIX')}_reference_documents.tsv"
clean = ->(v) { v.to_s.tr("\t\r\n", '   ').squeeze(' ').strip }
# Only columns the table has (17 Dec: there is no file_file_size; the first version failed on it).
wanted = %w[id reference_id file_file_name url created_at updated_at]
cols = wanted & ReferenceDocument.column_names
abort "missing columns: #{(wanted - cols).join(', ')}" unless (%w[id reference_id file_file_name] - cols).empty?
puts "columns: #{ReferenceDocument.column_names.join(', ')}"
rows = ReferenceDocument.order(:id).pluck(*cols.map(&:to_sym))
fi = cols.index('file_file_name'); ui = cols.index('url')
File.open(out, 'w') do |f|
  f.puts (['document_id', 'reference_id'] + cols.drop(2)).join("\t")
  rows.each { |r| f.puts r.map { |v| v.respond_to?(:iso8601) ? v.utc.iso8601 : v }.map(&clean).join("\t") }
end
per_ref = rows.group_by { |r| r[1] }.count { |_, v| v.size > 1 }
puts "#{rows.size} documents -> #{out}"
puts "with a file name: #{rows.count { |r| r[fi].present? }}; link only: #{ui ? rows.count { |r| r[fi].blank? && r[ui].present? } : '?'}; " \
     "references with more than one document: #{per_ref}"
