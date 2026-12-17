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
#   document_id, reference_id, file_file_name, file_file_size, url, created_at, updated_at

out = "#{ENV.fetch('OUT_PREFIX')}_reference_documents.tsv"
clean = ->(v) { v.to_s.tr("\t\r\n", '   ').squeeze(' ').strip }
cols = %i[id reference_id file_file_name file_file_size url created_at updated_at]
rows = ReferenceDocument.order(:id).pluck(*cols)
File.open(out, 'w') do |f|
  f.puts %w[document_id reference_id file_file_name file_file_size url created_at updated_at].join("\t")
  rows.each { |r| f.puts r.map { |v| v.respond_to?(:iso8601) ? v.utc.iso8601 : v }.map(&clean).join("\t") }
end
per_ref = rows.group_by { |r| r[1] }.count { |_, v| v.size > 1 }
puts "#{rows.size} documents -> #{out}"
puts "with a file name: #{rows.count { |r| r[2].present? }}; link only: #{rows.count { |r| r[2].blank? && r[4].present? }}; " \
     "references with more than one document: #{per_ref}"
